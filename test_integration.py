import os
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from minio import Minio

from backup import backup_file, restore_file
from metadata import initialize_database
from storage import ensure_bucket


@unittest.skipUnless(
    os.getenv("BACKUP_TEST_MINIO") == "1",
    "Set BACKUP_TEST_MINIO=1 to run tests against local MinIO",
)
class MinioIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.db = sqlite3.connect(":memory:", autocommit=True)
        self.addCleanup(self.db.close)
        initialize_database(self.db)

        self.client = Minio(
            "127.0.0.1:9000",
            os.getenv("MINIO_ROOT_USER", "backupdemo"),
            os.getenv("MINIO_ROOT_PASSWORD", "backup-local-demo-only"),
            secure=False,
        )
        self.bucket = f"backup-test-{uuid4().hex}"
        ensure_bucket(self.client, self.bucket)
        self.addCleanup(self.remove_test_bucket)

    def remove_test_bucket(self):
        for obj in self.client.list_objects(self.bucket, recursive=True):
            self.client.remove_object(self.bucket, obj.object_name)
        self.client.remove_bucket(self.bucket)

    def test_deduplicates_and_restores_an_old_version(self):
        original = self.root / "notes.txt"
        original.write_bytes(b"Original notes\n")
        self.assertEqual(
            backup_file(self.db, self.client, self.bucket, self.root, original),
            (1, True),
        )

        copy = self.root / "copy.txt"
        copy.write_bytes(original.read_bytes())
        self.assertEqual(
            backup_file(self.db, self.client, self.bucket, self.root, copy),
            (1, False),
        )
        self.assertEqual(len(list(self.client.list_objects(self.bucket))), 1)

        original.write_bytes(b"Edited notes\n")
        self.assertEqual(
            backup_file(self.db, self.client, self.bucket, self.root, original),
            (2, True),
        )
        original.unlink()

        restore_file(self.db, self.client, self.bucket, "notes.txt", 1, original)
        self.assertEqual(original.read_bytes(), b"Original notes\n")

        with self.assertRaises(FileExistsError):
            restore_file(self.db, self.client, self.bucket, "notes.txt", 2, original)
        self.assertEqual(original.read_bytes(), b"Original notes\n")

    def test_failed_upload_leaves_no_version(self):
        original = self.root / "notes.txt"
        original.write_bytes(b"Pending backup\n")

        with patch("backup.upload_if_missing", side_effect=OSError("upload failed")):
            with self.assertRaisesRegex(OSError, "upload failed"):
                backup_file(self.db, self.client, self.bucket, self.root, original)

        count = self.db.execute("SELECT COUNT(*) FROM file_versions").fetchone()[0]
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()

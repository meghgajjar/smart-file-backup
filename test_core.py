import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from hash_file import sha256_file
from metadata import initialize_database, mark_deleted, mark_present, record_version


class HashTests(unittest.TestCase):
    def test_hash_depends_on_contents(self):
        with TemporaryDirectory() as directory:
            original = Path(directory) / "original.txt"
            copy = Path(directory) / "copy.txt"
            original.write_bytes(b"abc")
            copy.write_bytes(b"abc")

            expected = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
            self.assertEqual(sha256_file(original), expected)
            self.assertEqual(sha256_file(copy), expected)

            copy.write_bytes(b"abcd")
            self.assertNotEqual(sha256_file(copy), expected)


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", autocommit=True)
        self.addCleanup(self.db.close)
        initialize_database(self.db)

    def test_unchanged_content_skips_version_and_edits_keep_history(self):
        self.assertEqual(record_version(self.db, "notes.txt", "a"), 1)
        self.assertIsNone(record_version(self.db, "notes.txt", "a"))
        self.assertEqual(record_version(self.db, "notes.txt", "b"), 2)
        self.assertEqual(record_version(self.db, "archive/notes.txt", "a"), 1)

        rows = self.db.execute(
            "SELECT path, version, content_hash FROM file_versions ORDER BY path, version"
        ).fetchall()
        self.assertEqual(
            rows,
            [("archive/notes.txt", 1, "a"), ("notes.txt", 1, "a"), ("notes.txt", 2, "b")],
        )

    def test_deletion_keeps_versions_and_can_be_cleared(self):
        record_version(self.db, "notes.txt", "a")

        self.assertFalse(mark_deleted(self.db, "never-backed-up.txt"))
        self.assertTrue(mark_deleted(self.db, "notes.txt"))
        self.assertFalse(mark_deleted(self.db, "notes.txt"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM file_versions").fetchone(), (1,))

        mark_present(self.db, "notes.txt")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM local_deletions").fetchone(), (0,))


if __name__ == "__main__":
    unittest.main()

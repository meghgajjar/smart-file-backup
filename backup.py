import shutil
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from minio import Minio

from hash_file import sha256_file
from metadata import record_version
from storage import upload_if_missing


def backup_file(
    db: sqlite3.Connection,
    client: Minio,
    bucket: str,
    root: Path,
    source: Path,
) -> tuple[int | None, bool]:
    source = source.resolve(strict=True)
    relative_path = source.relative_to(root.resolve(strict=True)).as_posix()

    if not source.is_file():
        raise ValueError(f"Expected a regular file: {source}")

    with TemporaryDirectory() as staging_dir:
        snapshot = Path(staging_dir) / "snapshot"
        shutil.copyfile(source, snapshot)
        content_hash = sha256_file(snapshot)
        uploaded = upload_if_missing(client, bucket, content_hash, snapshot)

    version = record_version(db, relative_path, content_hash)
    return version, uploaded
def restore_file(
    db: sqlite3.Connection,
    client: Minio,
    bucket: str,
    relative_path: str,
    version: int,
    destination: Path,
) -> None:
    row = db.execute(
        """
        SELECT content_hash
        FROM file_versions
        WHERE path = ? AND version = ?
        """,
        (relative_path, version),
    ).fetchone()

    if row is None:
        raise LookupError(f"No backup found for {relative_path}, version {version}")

    expected_hash = row[0]

    with TemporaryDirectory(dir=destination.parent) as staging_dir:
        downloaded = Path(staging_dir) / "download"
        client.fget_object(bucket, expected_hash, str(downloaded))

        if sha256_file(downloaded) != expected_hash:
            raise ValueError("Downloaded contents do not match the backup hash")

        destination.hardlink_to(downloaded)

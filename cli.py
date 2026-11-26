import argparse
import hashlib
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from minio import Minio
from minio.error import S3Error

from backup import backup_file, restore_file
from metadata import initialize_database
from storage import ensure_bucket
from watcher import watch_directory

def main() -> None:
    parser = argparse.ArgumentParser(description="Back up and restore files.")
    parser.add_argument("--root", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)

    backup = commands.add_parser("backup")
    backup.add_argument("path", type=Path)

    restore = commands.add_parser("restore")
    restore.add_argument("path")
    restore.add_argument("--version", type=int, required=True)
    restore.add_argument("--to", type=Path, required=True)

    commands.add_parser("list")
    commands.add_parser("watch")
    history = commands.add_parser("history")
    history.add_argument("path")

    args = parser.parse_args()

    try:
        root = args.root.resolve(strict=True)
        if not root.is_dir():
            raise ValueError(f"Backup root must be a directory: {root}")

        state_dir = Path.home() / ".local" / "state" / "file-backup-engine"
        state_dir.mkdir(parents=True, exist_ok=True)
        root_id = hashlib.sha256(os.fsencode(root)).hexdigest()
        db_path = state_dir / f"{root_id}.sqlite3"
        bucket = "file-backup-demo"

        with closing(sqlite3.connect(db_path, autocommit=True)) as db:
            initialize_database(db)

            if args.command == "list":
                rows = db.execute("""
                    SELECT path, MAX(version)
                    FROM file_versions
                    GROUP BY path
                    ORDER BY path
                """)
                for path, version in rows:
                    print(f"{path}  (latest: v{version})")
                return

            if args.command == "history":
                rows = db.execute(
                    """
                    SELECT version, created_at, content_hash
                    FROM file_versions
                    WHERE path = ?
                    ORDER BY version DESC
                    """,
                    (args.path,),
                ).fetchall()
                if not rows:
                    raise LookupError(f"No backups found for {args.path}")

                for version, created_at, content_hash in rows:
                    print(f"v{version}  {created_at}  {content_hash}")
                return

            client = Minio(
                "127.0.0.1:9000",
                os.getenv("MINIO_ROOT_USER", "backupdemo"),
                os.getenv("MINIO_ROOT_PASSWORD", "backup-local-demo-only"),
                secure=False,
            )

            if args.command in {"backup", "watch"}:
                ensure_bucket(client, bucket)

            if args.command == "watch":
                watch_directory(db, client, bucket, root)
                return

            if args.command == "backup":
                version, uploaded = backup_file(
                    db, client, bucket, root, root / args.path
                )
                if version is None:
                    print("Contents unchanged.")
                else:
                    action = "uploaded new object" if uploaded else "reused stored object"
                    print(f"Saved version {version} ({action}).")
            else:
                restore_file(db, client, bucket, args.path, args.version, args.to)
                print(f"Restored version {args.version} to {args.to}")

    except (OSError, ValueError, LookupError, sqlite3.Error, S3Error) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()

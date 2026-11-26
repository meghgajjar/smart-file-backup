import sqlite3
import stat
import sys
from pathlib import Path
from queue import Empty, Queue
from time import monotonic

from minio import Minio
from minio.error import S3Error
from urllib3.exceptions import MaxRetryError
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from backup import backup_file
from metadata import mark_deleted, mark_present


def watch_directory(
    db: sqlite3.Connection, client: Minio, bucket: str, root: Path
) -> None:
    changes: Queue[Path | None] = Queue()
    retry_at: dict[Path, float] = {}

    class BackupEvents(FileSystemEventHandler):
        def on_any_event(self, event):
            if event.is_directory:
                if event.event_type in {"created", "deleted", "moved"}:
                    changes.put(None)
                return

            if event.event_type in {"created", "modified", "deleted", "moved"}:
                if event.src_path:
                    changes.put(Path(event.src_path))
            if event.event_type == "moved" and event.dest_path:
                changes.put(Path(event.dest_path))

    def refresh_path(path: Path) -> None:
        if not path.is_relative_to(root):
            return

        relative_path = path.relative_to(root).as_posix()
        try:
            try:
                mode = path.lstat().st_mode
            except (FileNotFoundError, NotADirectoryError):
                if mark_deleted(db, relative_path):
                    print(f"{relative_path}: removed locally", flush=True)
                return

            if not stat.S_ISREG(mode):
                return

            version, uploaded = backup_file(db, client, bucket, root, path)
            mark_present(db, relative_path)
            if version is not None:
                action = "uploaded" if uploaded else "reused stored object"
                print(f"{relative_path}: saved v{version} ({action})", flush=True)
        except MaxRetryError:
            retry_at[path] = monotonic() + 2
            print(f"{relative_path}: MinIO unreachable, will retry", flush=True)
        except (OSError, ValueError, sqlite3.Error, S3Error) as error:
            print(f"Backup check failed for {path}: {error}", file=sys.stderr, flush=True)

    def scan() -> None:
        paths = set(root.rglob("*"))
        for (relative_path,) in db.execute("SELECT DISTINCT path FROM file_versions"):
            paths.add(root / relative_path)

        for path in sorted(paths):
            if path not in retry_at:
                refresh_path(path)

    observer = Observer()
    observer.schedule(BackupEvents(), str(root), recursive=True)
    observer.start()

    try:
        print(f"Watching {root}. Press Ctrl+C to stop.", flush=True)
        scan()

        while True:
            now = monotonic()
            for path, deadline in list(retry_at.items()):
                if deadline <= now:
                    del retry_at[path]
                    refresh_path(path)

            timeout = None
            if retry_at:
                timeout = max(0, min(retry_at.values()) - monotonic())

            try:
                path = changes.get(timeout=timeout)
            except Empty:
                continue

            if path is None:
                scan()
            elif path not in retry_at:
                refresh_path(path)
    except KeyboardInterrupt:
        print("\nWatcher stopped.")
    finally:
        observer.stop()
        observer.join()

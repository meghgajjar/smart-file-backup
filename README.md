# File Backup Engine

A single-machine backup tool written in Python. It watches a folder, saves changed file contents to MinIO, and keeps version history in SQLite. The CLI can back up a file manually, list saved files, show their history, and restore a selected version.

## Architecture

```mermaid
flowchart TD
    CLI["CLI commands"] --> Engine["Backup and restore engine"]
    Watcher["Filesystem watcher"] --> Engine
    Engine --> Objects["MinIO object storage"]
    Engine --> History["SQLite version history"]
```

- **Change detection.** SHA-256 uses the file contents. Saving the same bytes again does not add a version.
- **Deduplication.** The SHA-256 hash is the MinIO object key. Two paths with identical contents share one object and keep separate histories in SQLite.
- **Versioning.** SQLite records a version after the object is available in MinIO. Removing a file locally leaves its saved versions available.
- **Restore.** The engine checks the downloaded bytes against the stored hash and refuses to overwrite an existing destination.
- **Automatic backup.** The watcher scans at startup, then handles filesystem events. If MinIO is unreachable during a backup, the watcher retries the file while it is running.

## Setup

From the project directory, use Python 3.13 and a running Docker installation with Compose:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
docker compose up -d --build
curl -I http://127.0.0.1:9000/minio/health/live
```

A `200 OK` response means MinIO is ready. The CLI creates the demo bucket on the first backup or watch command. Compose builds MinIO from a pinned source release and stores objects in a named Docker volume. SQLite databases live under `~/.local/state/file-backup-engine/`, with one database per backup root.

## CLI

Replace `/path/to/folder` with the folder you want to back up. File arguments such as `notes.txt` are relative to that folder.

```bash
python cli.py --root /path/to/folder backup notes.txt
python cli.py --root /path/to/folder list
python cli.py --root /path/to/folder history notes.txt
python cli.py --root /path/to/folder restore notes.txt --version 1 --to ./recovered.txt
python cli.py --root /path/to/folder watch
```

Press `Ctrl+C` to stop watching.

## Demo

1. Create an empty folder with `mktemp -d` and run `watch` on it in one terminal.
2. In another terminal, create `notes.txt` in that folder. Wait for `saved v1`. Edit it and wait for `saved v2`.
3. Move `notes.txt` outside the watched folder. The watcher should report `removed locally`.
4. Use `history notes.txt` to see both versions. Restore version 2 to the original path and check its contents.
5. Copy the restored file to `archive/notes.txt` inside the watched folder. The watcher should report `saved v1 (reused stored object)` for the copy.

## Tests

```bash
python -m unittest -v test_core
BACKUP_TEST_MINIO=1 python -m unittest discover -v
```

The first command checks hashing and version history without MinIO. The second requires MinIO and also checks deduplication, restore, overwrite protection, and upload failure handling. GitHub Actions runs the full suite on pushes and pull requests.

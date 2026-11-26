import sqlite3


def initialize_database(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS file_versions (
            path TEXT NOT NULL,
            version INTEGER NOT NULL,
            content_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (path, version)
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS local_deletions (
            path TEXT PRIMARY KEY,
            deleted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)


def record_version(
    connection: sqlite3.Connection, path: str, content_hash: str
) -> int | None:
    row = connection.execute(
        """
        WITH latest AS (
            SELECT version, content_hash
            FROM file_versions
            WHERE path = :path
            ORDER BY version DESC
            LIMIT 1
        )
        INSERT INTO file_versions (path, version, content_hash)
        SELECT :path, COALESCE((SELECT version FROM latest), 0) + 1, :content_hash
        WHERE (SELECT content_hash FROM latest) IS NOT :content_hash
        RETURNING version
        """,
        {"path": path, "content_hash": content_hash},
    ).fetchone()
    return row[0] if row is not None else None


def mark_deleted(connection: sqlite3.Connection, path: str) -> bool:
    row = connection.execute(
        """
        INSERT OR IGNORE INTO local_deletions (path)
        SELECT ?
        WHERE EXISTS (SELECT 1 FROM file_versions WHERE path = ?)
        RETURNING path
        """,
        (path, path),
    ).fetchone()
    return row is not None


def mark_present(connection: sqlite3.Connection, path: str) -> None:
    connection.execute("DELETE FROM local_deletions WHERE path = ?", (path,))

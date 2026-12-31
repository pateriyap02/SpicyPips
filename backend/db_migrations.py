"""Versioned, lock-protected SQLite schema migrations for persistent account data."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import os
from pathlib import Path
import sqlite3
from typing import Callable


Migration = Callable[[sqlite3.Connection], None]


def _table_exists(db: sqlite3.Connection, name: str) -> bool:
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _admin_v1(db: sqlite3.Connection) -> None:
    db.execute("CREATE TABLE IF NOT EXISTS owner (id INTEGER PRIMARY KEY CHECK(id=1), email TEXT NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, expires REAL NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS market_gate (id INTEGER PRIMARY KEY CHECK(id=1), session_digest TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS attempts (scope TEXT NOT NULL, at REAL NOT NULL)")


def _admin_v2(db: sqlite3.Connection) -> None:
    columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
    if "principal" not in columns:
        db.execute("ALTER TABLE sessions ADD COLUMN principal TEXT NOT NULL DEFAULT 'password'")


def _users_v1(db: sqlite3.Connection) -> None:
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL, created_at TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires REAL NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS attempts (kind TEXT NOT NULL, scope TEXT NOT NULL, at REAL NOT NULL)")
    db.execute("CREATE INDEX IF NOT EXISTS attempt_lookup ON attempts(kind, scope, at)")
    db.execute("CREATE TABLE IF NOT EXISTS workspaces (user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, watchlist TEXT NOT NULL, preferences TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS reports (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, title TEXT NOT NULL, snapshot TEXT NOT NULL, created_at TEXT NOT NULL)")
    db.execute("CREATE INDEX IF NOT EXISTS report_owner ON reports(user_id, created_at DESC)")


def _users_v2(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS google_profiles (
        user_id TEXT PRIMARY KEY,
        display_name TEXT NOT NULL,
        avatar BLOB,
        avatar_mime TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        CHECK ((avatar IS NULL AND avatar_mime IS NULL) OR (avatar IS NOT NULL AND avatar_mime='image/webp'))
    )""")


# Append numbered migrations; never edit a migration after it has shipped.
# Tuple position + 1 is the database's PRAGMA user_version.
MIGRATIONS: dict[str, tuple[Migration, ...]] = {
    "admin": (_admin_v1, _admin_v2),
    "users": (_users_v1, _users_v2),
}


def sqlite_backup(source: Path, destination: Path) -> None:
    """Create a transactionally consistent SQLite copy, including committed WAL data."""
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(destination.parent, 0o700)
    destination.touch(mode=0o600, exist_ok=False)
    os.chmod(destination, 0o600)
    try:
        with sqlite3.connect(source, timeout=30) as source_db, sqlite3.connect(destination, timeout=30) as target_db:
            source_db.execute("PRAGMA busy_timeout=30000")
            source_db.backup(target_db, pages=256, sleep=0.05)
            check = target_db.execute("PRAGMA integrity_check").fetchone()
            if not check or check[0] != "ok":
                raise RuntimeError("SQLite backup failed its integrity check.")
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    os.chmod(destination, 0o600)


def _backup_name(path: Path, old_version: int, new_version: int) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = path.parent / "migration-backups"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    return folder / f"{path.stem}.pre-v{old_version}-to-v{new_version}-{stamp}.sqlite3"


def migrate_database(path: Path, database: str) -> int:
    """Adopt or migrate an account database before requests are served.

    Existing unversioned databases are copied with SQLite's backup API before
    any DDL. DDL and PRAGMA user_version updates commit together; a failed
    migration rolls back and leaves the snapshot available for recovery.
    """
    if database not in MIGRATIONS:
        raise ValueError("Unknown MyAlgo database type.")
    path = path.expanduser().resolve()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    lock_path = path.with_name(path.name + ".migration.lock")
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    os.chmod(lock_path, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        existed_with_data = path.is_file() and path.stat().st_size > 0
        with sqlite3.connect(path, timeout=30) as db:
            os.chmod(path, 0o600)
            db.execute("PRAGMA busy_timeout=30000")
            db.execute("PRAGMA foreign_keys=ON")
            current = int(db.execute("PRAGMA user_version").fetchone()[0])
            migrations = MIGRATIONS[database]
            target = len(migrations)
            if current > target:
                raise RuntimeError(f"The {database} database schema is newer than this MyAlgo release.")
            if current == target:
                integrity = db.execute("PRAGMA integrity_check").fetchone()
                if not integrity or integrity[0] != "ok":
                    raise RuntimeError(f"The {database} database failed its integrity check.")
                return current

            if existed_with_data:
                sqlite_backup(path, _backup_name(path, current, target))

            db.execute("BEGIN EXCLUSIVE")
            locked_version = int(db.execute("PRAGMA user_version").fetchone()[0])
            if locked_version != current:
                raise RuntimeError(f"The {database} database changed while migration was starting; retry startup.")
            try:
                for index in range(current, target):
                    migrations[index](db)
                    db.execute(f"PRAGMA user_version={index + 1}")
                integrity = db.execute("PRAGMA integrity_check").fetchone()
                if not integrity or integrity[0] != "ok":
                    raise RuntimeError(f"The migrated {database} database failed its integrity check.")
                db.commit()
            except Exception:
                db.rollback()
                raise
            os.chmod(path, 0o600)
            return target
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)

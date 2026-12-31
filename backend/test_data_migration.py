import json
import io
import sqlite3
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from backend.admin_access import AdminAccess
from backend.data_migration import BundleError, export_bundle, import_bundle
from backend.db_migrations import MIGRATIONS, migrate_database, sqlite_backup
from backend.local_users import LocalUsers


def test_admin_legacy_database_is_backed_up_migrated_and_idempotent(tmp_path):
    path = tmp_path / "admin/access.sqlite3"
    path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE owner (id INTEGER PRIMARY KEY, email TEXT NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL)")
        db.execute("CREATE TABLE sessions (digest TEXT PRIMARY KEY, expires REAL NOT NULL)")
        db.execute("CREATE TABLE market_gate (id INTEGER PRIMARY KEY, session_digest TEXT NOT NULL)")
        db.execute("CREATE TABLE attempts (scope TEXT NOT NULL, at REAL NOT NULL)")
        db.execute("INSERT INTO owner VALUES (1, 'owner@example.test', 'salt', 'password-hash')")
        db.execute("INSERT INTO sessions VALUES ('session-digest', 9999999999)")
        db.execute("INSERT INTO market_gate VALUES (1, 'session-digest')")

    access = AdminAccess(path)
    access.ensure_migrated()
    with access.database() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("SELECT email, password_hash FROM owner").fetchone() == ('owner@example.test', 'password-hash')
        assert db.execute("SELECT principal FROM sessions").fetchone()[0] == 'password'
        assert db.execute("SELECT session_digest FROM market_gate").fetchone()[0] == 'session-digest'
    backups = list((path.parent / "migration-backups").glob("*.sqlite3"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as backup:
        assert backup.execute("PRAGMA user_version").fetchone()[0] == 0
        assert backup.execute("SELECT email FROM owner").fetchone()[0] == 'owner@example.test'
        assert 'principal' not in {row[1] for row in backup.execute("PRAGMA table_info(sessions)")}

    access.ensure_migrated()
    assert len(list((path.parent / "migration-backups").glob("*.sqlite3"))) == 1


def test_existing_user_database_is_preserved_and_concurrent_migration_is_safe(tmp_path):
    path = tmp_path / "users/users.sqlite3"
    path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("CREATE TABLE users (id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL, salt TEXT NOT NULL, password_hash TEXT NOT NULL, created_at TEXT NOT NULL)")
        db.execute("CREATE TABLE sessions (digest TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires REAL NOT NULL)")
        db.execute("CREATE TABLE attempts (kind TEXT NOT NULL, scope TEXT NOT NULL, at REAL NOT NULL)")
        db.execute("CREATE TABLE workspaces (user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, watchlist TEXT NOT NULL, preferences TEXT NOT NULL)")
        db.execute("CREATE TABLE reports (id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, title TEXT NOT NULL, snapshot TEXT NOT NULL, created_at TEXT NOT NULL)")
        db.execute("INSERT INTO users VALUES ('u1', 'user@example.test', 'User', 'salt', 'password-hash', '2026-01-01T00:00:00Z')")
        db.execute("INSERT INTO workspaces VALUES ('u1', '[\"AAA\"]', '{\"sort\":\"az\"}')")
        db.execute("INSERT INTO reports VALUES ('r1', 'u1', 'Snapshot', '{\"signals\":[]}', '2026-01-02T00:00:00Z')")

    users_a, users_b = LocalUsers(path), LocalUsers(path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda store: store.ensure_migrated(), (users_a, users_b)))
    with users_a.database() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("SELECT password_hash FROM users WHERE id='u1'").fetchone()[0] == 'password-hash'
        assert json.loads(db.execute("SELECT watchlist FROM workspaces WHERE user_id='u1'").fetchone()[0]) == ['AAA']
        assert db.execute("SELECT title FROM reports WHERE id='r1'").fetchone()[0] == 'Snapshot'
    assert len(list((path.parent / "migration-backups").glob("*.sqlite3"))) == 1


def test_failed_schema_migration_rolls_back_transaction_and_keeps_snapshot(tmp_path):
    path = tmp_path / "account.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE preserved (value TEXT NOT NULL)")
        db.execute("INSERT INTO preserved VALUES ('kept')")

    def failing_migration(db):
        db.execute("CREATE TABLE should_rollback (value TEXT)")
        raise RuntimeError("fixture migration failure")

    MIGRATIONS["fixture_failure"] = (failing_migration,)
    try:
        with pytest.raises(RuntimeError, match="fixture migration failure"):
            migrate_database(path, "fixture_failure")
    finally:
        del MIGRATIONS["fixture_failure"]

    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert db.execute("SELECT value FROM preserved").fetchone()[0] == 'kept'
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name='should_rollback'").fetchone() is None
    assert len(list((tmp_path / "migration-backups").glob("*.sqlite3"))) == 1


def test_sqlite_backup_api_includes_committed_wal_data(tmp_path):
    source, target = tmp_path / "source.sqlite3", tmp_path / "snapshot.sqlite3"
    with sqlite3.connect(source) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE values_table (value TEXT)")
        db.execute("INSERT INTO values_table VALUES ('committed-in-wal')")
    sqlite_backup(source, target)
    with sqlite3.connect(target) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == 'ok'
        assert db.execute("SELECT value FROM values_table").fetchone()[0] == 'committed-in-wal'


def _seed_accounts(admin_path: Path, users_path: Path):
    admin = AdminAccess(admin_path)
    with admin.database() as db:
        db.execute("INSERT INTO owner VALUES (1, 'owner@example.test', 'salt', 'owner-hash')")
        db.execute("INSERT INTO sessions (digest, expires, principal) VALUES ('old-admin-session', 9999999999, 'password')")
        db.execute("INSERT INTO market_gate VALUES (1, 'old-admin-session')")
        db.execute("INSERT INTO attempts VALUES ('client-hash', 1)")
    users = LocalUsers(users_path)
    with users.database() as db:
        db.execute("INSERT INTO users VALUES ('u1', 'user@example.test', 'User', 'salt', 'user-hash', '2026-01-01T00:00:00Z')")
        db.execute("INSERT INTO sessions VALUES ('old-user-session', 'u1', 9999999999)")
        db.execute("INSERT INTO attempts VALUES ('login', 'client-hash', 1)")
        db.execute("INSERT INTO workspaces VALUES ('u1', '[\"AAA\"]', '{\"sort\":\"az\"}')")
        db.execute("INSERT INTO reports VALUES ('r1', 'u1', 'Snapshot', '{\"signals\":[]}', '2026-01-02T00:00:00Z')")


def test_export_import_preserves_accounts_and_results_but_resets_sessions(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    admin_path, users_path = source / ".myalgo_admin/access.sqlite3", source / ".myalgo_users/users.sqlite3"
    _seed_accounts(admin_path, users_path)
    (source / "results/run1").mkdir(parents=True)
    (source / "results/run1/signals.csv").write_text("Stock name\nAAA\n")
    (source / "data_cache/terminal/jobs/job1").mkdir(parents=True)
    (source / "data_cache/terminal/jobs/job1/job.json").write_text('{"state":"complete"}')
    (source / "data_cache/terminal/jobs/job1/result.json").write_text('{"signals":[]}')
    (source / "data_cache/daily").mkdir(parents=True)
    (source / "data_cache/daily/AAA.json").write_text('{"candles":[]}')
    (source / "kite_session.json").write_text('{"access_token":"must-not-export"}')
    (source / "credentials.rtf").write_text("api_secret=must-not-export")
    (source / ".kite_login_flows").mkdir()
    (source / ".kite_login_flows/pending.json").write_text('{"api_secret":"must-not-export"}')

    active = source / "data_cache/screenings/jobs/active"
    active.mkdir(parents=True)
    (active / "job.json").write_text('{"state":"running"}')
    output = tmp_path / "private-transfer.tar.gz"
    with pytest.raises(BundleError, match="unfinished"):
        export_bundle(output, project_root=source, admin_db=admin_path, users_db=users_path)
    assert not output.exists()
    (active / "job.json").write_text('{"state":"complete"}')

    result = export_bundle(output, project_root=source, admin_db=admin_path, users_db=users_path)
    assert output.stat().st_mode & 0o777 == 0o600
    with tarfile.open(output, "r:gz") as archive:
        names = set(archive.getnames())
        assert "results/run1/signals.csv" in names
        assert "data_cache/terminal/jobs/job1/result.json" in names
        assert "data_cache/daily/AAA.json" not in names
        assert "kite_session.json" not in names
        assert "credentials.rtf" not in names
        assert ".kite_login_flows/pending.json" not in names
        manifest = json.load(archive.extractfile("manifest.json"))
        assert "Password hashes retained" in manifest["authentication"]

    # Portable export redacts login state in the archive, never in the source.
    with sqlite3.connect(admin_path) as db:
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM market_gate").fetchone()[0] == 1
    with sqlite3.connect(users_path) as db:
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1

    destination = tmp_path / "destination"
    destination.mkdir()
    imported_admin = destination / ".myalgo_admin/access.sqlite3"
    imported_users = destination / ".myalgo_users/users.sqlite3"
    imported = import_bundle(output, project_root=destination, admin_db=imported_admin, users_db=imported_users)
    assert imported["files"] == result["files"]
    with sqlite3.connect(imported_admin) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("SELECT password_hash FROM owner").fetchone()[0] == 'owner-hash'
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM market_gate").fetchone()[0] == 0
    with sqlite3.connect(imported_users) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='google_profiles'").fetchone()
        assert db.execute("SELECT password_hash FROM users WHERE id='u1'").fetchone()[0] == 'user-hash'
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
        assert json.loads(db.execute("SELECT watchlist FROM workspaces WHERE user_id='u1'").fetchone()[0]) == ['AAA']
        assert db.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 1
    assert (destination / "results/run1/signals.csv").read_text().endswith("AAA\n")
    assert (destination / "data_cache/terminal/jobs/job1/result.json").exists()
    assert not (destination / "data_cache/daily/AAA.json").exists()

    with pytest.raises(BundleError, match="existing analysis jobs"):
        import_bundle(output, project_root=destination, admin_db=imported_admin, users_db=imported_users)
    assert imported_admin.is_file() and imported_users.is_file()


def test_corrupt_archive_is_rejected_before_import_changes_destination(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "results/run1").mkdir(parents=True)
    payload = source / "results/run1/signals.csv"
    payload.write_text("original")
    archive_path = tmp_path / "backup.tar.gz"
    export_bundle(archive_path, project_root=source,
                  admin_db=source / "admin-does-not-exist.sqlite3",
                  users_db=source / "users-does-not-exist.sqlite3")

    tampered = tmp_path / "tampered.tar.gz"
    with tarfile.open(archive_path, "r:gz") as original, tarfile.open(tampered, "w:gz") as output:
        for member in original.getmembers():
            stream = original.extractfile(member)
            data = stream.read() if stream else b""
            if member.name == "results/run1/signals.csv":
                data = b"tampered"
            info = tarfile.TarInfo(member.name)
            info.size = len(data)
            output.addfile(info, io.BytesIO(data))

    destination = tmp_path / "destination"
    destination.mkdir()
    with pytest.raises(BundleError, match="checksum"):
        import_bundle(tampered, project_root=destination,
                      admin_db=destination / "admin-does-not-exist.sqlite3",
                      users_db=destination / "users-does-not-exist.sqlite3")
    assert not (destination / "results/run1/signals.csv").exists()


def test_import_migration_failure_removes_partial_import_and_keeps_target_empty(tmp_path, monkeypatch):
    import backend.data_migration as migration

    source = tmp_path / "source"
    source.mkdir()
    admin_path, users_path = source / "admin.sqlite3", source / "users.sqlite3"
    _seed_accounts(admin_path, users_path)
    (source / "results/run1").mkdir(parents=True)
    (source / "results/run1/signals.csv").write_text("Stock name\nAAA\n")
    archive = tmp_path / "backup.tar.gz"
    export_bundle(archive, project_root=source, admin_db=admin_path, users_db=users_path)

    destination = tmp_path / "destination"
    destination.mkdir()
    target_admin, target_users = destination / "admin.sqlite3", destination / "users.sqlite3"

    def fail_migration(path, kind):
        raise RuntimeError("fixture migration failure")

    monkeypatch.setattr(migration, "migrate_database", fail_migration)
    with pytest.raises(RuntimeError, match="fixture migration failure"):
        import_bundle(archive, project_root=destination, admin_db=target_admin, users_db=target_users)
    assert not target_admin.exists()
    assert not target_users.exists()
    assert not (destination / "results/run1/signals.csv").exists()

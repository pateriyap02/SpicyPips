"""Private, validated export/import bundles for moving Spicy Pips between hosts.

Portable bundles include account/workspace databases and completed analysis
outputs. They intentionally omit login sessions, broker credentials/session
tokens, pending OAuth flows, and rebuildable market/logo caches.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from typing import Iterable
import uuid

from backend.db_migrations import MIGRATIONS, migrate_database, sqlite_backup


PROJECT_ROOT = Path(__file__).resolve().parent.parent
BUNDLE_FORMAT = "myalgo-portable-data"
BUNDLE_VERSION = 1
JOB_KINDS = ("terminal", "backtests", "screenings")
MAX_ARCHIVE_FILES = 100_000


class BundleError(RuntimeError):
    pass


def configured_databases(project_root: Path = PROJECT_ROOT) -> tuple[Path, Path]:
    session = Path(os.environ.get("KITE_SESSION_PATH", str(project_root / "kite_session.json"))).expanduser()
    admin = Path(os.environ.get("MYALGO_ADMIN_DB", str(session.parent / ".myalgo_admin/access.sqlite3"))).expanduser()
    users = Path(os.environ.get("MYALGO_USERS_DB", str(session.parent / ".myalgo_users/users.sqlite3"))).expanduser()
    return admin.resolve(), users.resolve()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_files(root: Path) -> Iterable[Path]:
    if not root.exists():
        return
    if root.is_symlink():
        raise BundleError("A data directory is a symbolic link; export stopped for safety.")
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise BundleError("A data file is a symbolic link; export stopped for safety.")
        if path.is_file():
            yield path


def _job_roots(project_root: Path) -> list[Path]:
    roots = []
    for kind in JOB_KINDS:
        jobs = project_root / "data_cache" / kind / "jobs"
        if not jobs.exists():
            continue
        if jobs.is_symlink():
            raise BundleError("A job directory is a symbolic link; export stopped for safety.")
        for job_file in sorted(jobs.glob("*/job.json")):
            if job_file.is_symlink():
                raise BundleError("A job record is a symbolic link; export stopped for safety.")
            try:
                job = json.loads(job_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise BundleError("A job record is unreadable; export stopped to avoid an incomplete archive.") from None
            if job.get("state") in {"queued", "running"}:
                raise BundleError("An unfinished scan or analysis exists; let it finish before exporting data.")
            roots.append(job_file.parent)
    return roots


def _portable_database(source: Path, staged: Path, kind: str) -> None:
    migrate_database(source, kind)
    sqlite_backup(source, staged)
    with sqlite3.connect(staged, timeout=30) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        if kind == "admin":
            db.execute("DELETE FROM sessions")
            db.execute("DELETE FROM market_gate")
            db.execute("DELETE FROM attempts")
        else:
            db.execute("DELETE FROM sessions")
            db.execute("DELETE FROM attempts")
        db.commit()
        result = db.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise BundleError("A prepared account database failed its integrity check.")
    os.chmod(staged, 0o600)


def _collect_bundle_files(stage: Path, project_root: Path,
                          admin_db: Path, users_db: Path) -> list[dict]:
    entries: list[dict] = []
    databases = ((admin_db, "sqlite/admin.sqlite3", "admin"),
                 (users_db, "sqlite/users.sqlite3", "users"))
    for source, archive_name, kind in databases:
        if source.is_file():
            staged = stage / archive_name
            staged.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            _portable_database(source, staged, kind)
            entries.append({"path": archive_name, "size": staged.stat().st_size,
                            "sha256": _sha256(staged)})

    roots = [(project_root / "results", "results")]
    for kind in JOB_KINDS:
        roots.append((project_root / "data_cache" / kind / "jobs", f"data_cache/{kind}/jobs"))
    allowed_jobs = {path.resolve() for path in _job_roots(project_root)}
    for source_root, archive_root in roots:
        if archive_root.startswith("data_cache/") and source_root.exists():
            selected = [root for root in allowed_jobs if root == source_root.resolve() or source_root.resolve() in root.parents]
            files = (path for root in selected for path in _safe_files(root))
        else:
            files = _safe_files(source_root)
        for source in files:
            relative = source.relative_to(project_root).as_posix()
            staged = stage / relative
            staged.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(source, staged)
            os.chmod(staged, 0o600)
            entries.append({"path": relative, "size": staged.stat().st_size,
                            "sha256": _sha256(staged)})
    entries.sort(key=lambda item: item["path"])
    return entries


def _contains_admin_owner(stage: Path, entries: list[dict]) -> bool:
    if "sqlite/admin.sqlite3" not in {entry["path"] for entry in entries}:
        return False
    with sqlite3.connect(stage / "sqlite/admin.sqlite3") as db:
        return db.execute("SELECT 1 FROM owner LIMIT 1").fetchone() is not None


def export_bundle(output: Path, *, project_root: Path = PROJECT_ROOT,
                  admin_db: Path | None = None, users_db: Path | None = None) -> dict:
    """Write an owner-readable portable snapshot without changing source files."""
    project_root = project_root.expanduser().resolve()
    default_admin, default_users = configured_databases(project_root)
    admin_db = (admin_db or default_admin).expanduser().resolve()
    users_db = (users_db or default_users).expanduser().resolve()
    output = output.expanduser().resolve()
    _job_roots(project_root)  # Fail before opening databases if work is unfinished.
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="myalgo-export-") as temp_name:
        stage = Path(temp_name)
        entries = _collect_bundle_files(stage, project_root, admin_db, users_db)
        if len(entries) > MAX_ARCHIVE_FILES:
            raise BundleError("The export contains too many files; no archive was created.")
        versions = {}
        for entry in entries:
            if entry["path"] in {"sqlite/admin.sqlite3", "sqlite/users.sqlite3"}:
                with sqlite3.connect(stage / entry["path"]) as db:
                    versions[entry["path"]] = int(db.execute("PRAGMA user_version").fetchone()[0])
        manifest = {
            "format": BUNDLE_FORMAT,
            "format_version": BUNDLE_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "database_versions": versions,
            "authentication": "Password hashes retained; all admin/user sessions and rate-limit records cleared.",
            "administrator_account_included": _contains_admin_owner(stage, entries),
            "omitted": ["Kite credentials and access token", "pending broker sign-in flows",
                        "Supabase-hosted workspaces/reports", "daily price/universe/logo caches",
                        "unfinished jobs"],
            "files": entries,
        }
        manifest_path = stage / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        os.chmod(manifest_path, 0o600)

        fd, temp_archive_name = tempfile.mkstemp(prefix=".myalgo-export-", suffix=".tar.gz", dir=output.parent)
        os.close(fd)
        temp_archive = Path(temp_archive_name)
        try:
            os.chmod(temp_archive, 0o600)
            with tarfile.open(temp_archive, "w:gz") as archive:
                archive.add(manifest_path, arcname="manifest.json", recursive=False)
                for entry in entries:
                    archive.add(stage / entry["path"], arcname=entry["path"], recursive=False)
            os.replace(temp_archive, output)
        except Exception:
            temp_archive.unlink(missing_ok=True)
            raise
    os.chmod(output, 0o600)
    return {"archive": output, "files": len(entries), "database_versions": versions}


def _safe_archive_path(value: str) -> str:
    path = PurePosixPath(value)
    if not value or path.is_absolute() or ".." in path.parts or "\\" in value or str(path) != value:
        raise BundleError("The archive contains an unsafe path.")
    return value


def _allowed_target(value: str) -> bool:
    if value in {"sqlite/admin.sqlite3", "sqlite/users.sqlite3"}:
        return True
    path = PurePosixPath(value)
    if path.parts[:1] == ("results",) and len(path.parts) > 1:
        return True
    return (len(path.parts) > 4 and path.parts[0] == "data_cache" and
            path.parts[1] in JOB_KINDS and path.parts[2] == "jobs")


def _validate_sqlite(path: Path, kind: str) -> None:
    with sqlite3.connect(path) as db:
        result = db.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise BundleError("An account database failed its integrity check.")
        version = int(db.execute("PRAGMA user_version").fetchone()[0])
        if version > len(MIGRATIONS[kind]):
            raise BundleError("An account database was created by a newer Spicy Pips release.")
        expected = ("owner", "sessions", "market_gate", "attempts") if kind == "admin" else (
            "users", "sessions", "attempts", "workspaces", "reports")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if version and not set(expected).issubset(tables):
            raise BundleError("An account database is missing required tables.")


def _read_and_stage_archive(archive_path: Path, stage: Path) -> tuple[dict, list[dict]]:
    try:
        with tarfile.open(archive_path, "r:gz") as archive:
            members = archive.getmembers()
            if len(members) > MAX_ARCHIVE_FILES + 1:
                raise BundleError("The archive contains too many files.")
            by_name = {}
            for member in members:
                name = _safe_archive_path(member.name)
                if name in by_name or not member.isfile():
                    raise BundleError("The archive contains duplicate or unsupported entries.")
                by_name[name] = member
            manifest_member = by_name.get("manifest.json")
            if manifest_member is None or manifest_member.size > 16 * 1024 * 1024:
                raise BundleError("The archive manifest is missing or too large.")
            stream = archive.extractfile(manifest_member)
            manifest = json.loads(stream.read().decode("utf-8"))
            if manifest.get("format") != BUNDLE_FORMAT or manifest.get("format_version") != BUNDLE_VERSION:
                raise BundleError("This Spicy Pips data bundle format is not supported.")
            entries = manifest.get("files")
            if not isinstance(entries, list) or len(entries) > MAX_ARCHIVE_FILES:
                raise BundleError("The archive manifest has an invalid file list.")
            expected = {"manifest.json"}
            for entry in entries:
                name = _safe_archive_path(entry.get("path", ""))
                if name in expected or not _allowed_target(name):
                    raise BundleError("The archive requests a path that Spicy Pips does not import.")
                expected.add(name)
                member = by_name.get(name)
                if member is None or member.size != entry.get("size"):
                    raise BundleError("An archive file is missing or has an unexpected size.")
                destination = stage / name
                destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                source = archive.extractfile(member)
                digest = hashlib.sha256()
                total = 0
                with destination.open("xb") as output:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        total += len(chunk)
                        digest.update(chunk)
                        output.write(chunk)
                os.chmod(destination, 0o600)
                if total != entry["size"] or digest.hexdigest() != entry.get("sha256"):
                    raise BundleError("An archive file failed its checksum.")
            if set(by_name) != expected:
                raise BundleError("The archive contains unlisted files.")
    except (tarfile.TarError, OSError, UnicodeError, json.JSONDecodeError, AttributeError, TypeError, KeyError) as exc:
        if isinstance(exc, BundleError):
            raise
        raise BundleError("The data archive is unreadable or malformed.") from None

    for name, kind in (("sqlite/admin.sqlite3", "admin"), ("sqlite/users.sqlite3", "users")):
        path = stage / name
        if path.exists():
            _validate_sqlite(path, kind)
    return manifest, entries


def _target_path(name: str, project_root: Path, admin_db: Path, users_db: Path) -> Path:
    if name == "sqlite/admin.sqlite3":
        return admin_db
    if name == "sqlite/users.sqlite3":
        return users_db
    return project_root / PurePosixPath(name)


def _assert_fresh_data_targets(project_root: Path) -> None:
    durable_roots = [project_root / "results"] + [
        project_root / "data_cache" / kind / "jobs" for kind in JOB_KINDS]
    for root in durable_roots:
        if root.is_symlink():
            raise BundleError("The destination contains a symbolic link; import stopped safely.")
        if root.exists() and any(path.is_file() for path in root.rglob("*")):
            raise BundleError("The destination already contains durable results or jobs; import into fresh data paths.")


def import_bundle(archive_path: Path, *, project_root: Path = PROJECT_ROOT,
                  admin_db: Path | None = None, users_db: Path | None = None) -> dict:
    """Import a validated bundle only into non-conflicting destination paths."""
    project_root = project_root.expanduser().resolve()
    default_admin, default_users = configured_databases(project_root)
    admin_db = (admin_db or default_admin).expanduser().resolve()
    users_db = (users_db or default_users).expanduser().resolve()
    archive_path = archive_path.expanduser().resolve()
    if not archive_path.is_file():
        raise BundleError("The data archive was not found.")
    if _job_roots(project_root):
        raise BundleError("The destination has existing analysis jobs; import into fresh data paths.")
    _assert_fresh_data_targets(project_root)

    created: list[Path] = []
    with tempfile.TemporaryDirectory(prefix="myalgo-import-") as temp_name:
        stage = Path(temp_name)
        manifest, entries = _read_and_stage_archive(archive_path, stage)
        targets = [(stage / entry["path"], _target_path(entry["path"], project_root, admin_db, users_db))
                   for entry in entries]
        conflicts = [target for _, target in targets if target.exists()]
        if conflicts:
            raise BundleError("The import destination already contains data; no files were replaced.")
        try:
            for source, target in targets:
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                temporary = target.with_name(f".{target.name}.import-{uuid.uuid4().hex}")
                try:
                    shutil.copyfile(source, temporary)
                    os.chmod(temporary, 0o600)
                    os.link(temporary, target)
                except FileExistsError:
                    raise BundleError("The import destination changed during import; no existing file was overwritten.") from None
                finally:
                    temporary.unlink(missing_ok=True)
                created.append(target)

            if admin_db.is_file():
                migrate_database(admin_db, "admin")
            if users_db.is_file():
                migrate_database(users_db, "users")
        except Exception:
            for path in reversed(created):
                path.unlink(missing_ok=True)
            raise
    return {"files": len(entries), "database_versions": manifest.get("database_versions", {})}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Back up or migrate Spicy Pips account data and completed results.")
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="Create a private portable backup archive.")
    backup.add_argument("--output", required=True, type=Path)
    export = commands.add_parser("export", help="Alias for backup, used for first-host migration.")
    export.add_argument("--output", required=True, type=Path)
    validate = commands.add_parser("validate", help="Validate a backup without importing it.")
    validate.add_argument("archive", type=Path)
    for name, description in (("import", "Import into a fresh destination."),
                              ("restore", "Alias for import; existing files are never overwritten.")):
        restore = commands.add_parser(name, help=description)
        restore.add_argument("archive", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command in {"backup", "export"}:
            result = export_bundle(args.output)
            print(f"Created private Spicy Pips data archive ({result['files']} files). Store it securely; login sessions and broker tokens are not included.")
        elif args.command == "validate":
            with tempfile.TemporaryDirectory(prefix="myalgo-validate-") as temp_name:
                manifest, entries = _read_and_stage_archive(args.archive.expanduser().resolve(), Path(temp_name))
            owner_state = "included" if manifest.get("administrator_account_included") else "not included"
            print(f"Archive valid: {len(entries)} files, format version {manifest['format_version']}; administrator account {owner_state}. No data was changed.")
        else:
            result = import_bundle(args.archive)
            print(f"Imported {result['files']} files into fresh Spicy Pips data paths. Existing data was not overwritten.")
    except (BundleError, OSError, sqlite3.Error, RuntimeError) as exc:
        print(f"Spicy Pips data operation stopped safely: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

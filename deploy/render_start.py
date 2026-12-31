"""Start the single Render API process with all mutable state on its disk."""

from __future__ import annotations

import os
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = Path("/var/data")


def storage_directory(value):
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError("The persistent storage directory must be absolute.")
    return path.resolve()


def prepare_storage(root: Path, data_dir: Path):
    """Link existing engine paths to disk without moving or replacing data.

    Render checks out a fresh source tree for each release. Only the mounted
    disk survives it. Check every source and destination before creating links,
    so a mistaken local invocation cannot delete or silently hide old reports.
    """
    root, data_dir = Path(root).resolve(), storage_directory(data_dir)
    sources = [root / name for name in ("data_cache", "results")]
    if data_dir == root or any(data_dir.is_relative_to(source) for source in sources):
        raise ValueError("Persistent storage must be separate from engine paths.")
    if data_dir.exists() and not data_dir.is_dir():
        raise ValueError("The persistent storage directory is not a directory.")
    pairs = [(source, data_dir / source.name) for source in sources]
    for source, target in pairs:
        if target.is_symlink() or (target.exists() and not target.is_dir()):
            raise ValueError("A persistent engine directory is not a regular directory.")
        if source.is_symlink():
            if source.resolve() != target:
                raise ValueError("An engine path points to different storage; nothing was replaced.")
        elif source.exists():
            raise ValueError("An engine path already contains data; migrate it privately before starting.")
    private = data_dir / "private"
    if private.is_symlink() or (private.exists() and not private.is_dir()):
        raise ValueError("Private runtime storage must be a regular directory.")

    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(data_dir, 0o700)
    for source, target in pairs:
        target.mkdir(mode=0o700, exist_ok=True)
        if not source.is_symlink():
            source.symlink_to(target, target_is_directory=True)
    private.mkdir(mode=0o700, exist_ok=True)
    os.chmod(private, 0o700)


def runtime_environment(data_dir: Path, environ):
    """Keep sessions, account databases and the adjacent portfolio on disk."""
    data_dir = storage_directory(data_dir)
    environment = dict(environ)
    for name, relative in {
        "KITE_SESSION_PATH": "private/kite_session.json",
        "MYALGO_ADMIN_DB": "private/admin/access.sqlite3",
        "MYALGO_USERS_DB": "private/users/users.sqlite3",
    }.items():
        environment.setdefault(name, str(data_dir / relative))
        path = Path(environment[name]).expanduser()
        if not path.is_absolute() or not path.resolve().is_relative_to(data_dir):
            raise ValueError("Runtime account and session paths must stay on the persistent disk.")
    environment["MYALGO_ALLOW_LOCAL_SETUP"] = "0"
    environment.setdefault("PYTHONUNBUFFERED", "1")
    environment.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    return environment


def uvicorn_command(port="10000", python=sys.executable):
    value = str(port)
    if not re.fullmatch(r"[0-9]{1,5}", value) or not 1 <= int(value) <= 65535:
        raise ValueError("PORT must be a valid TCP port number.")
    return [python, "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0",
            "--port", value, "--workers", "1", "--no-access-log"]


def main():
    try:
        data_dir = storage_directory(os.environ.get("MYALGO_DATA_DIR", DEFAULT_DATA_DIR))
        environment = runtime_environment(data_dir, os.environ)
        command = uvicorn_command(environment.get("PORT", "10000"))
        prepare_storage(ROOT, data_dir)
    except (OSError, ValueError) as error:
        # These errors describe storage/configuration, never credential values.
        print(f"Render API startup stopped: {error}", file=sys.stderr)
        return 1
    os.chdir(ROOT)
    os.execve(command[0], command, environment)


if __name__ == "__main__":
    sys.exit(main())

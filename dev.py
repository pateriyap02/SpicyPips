#!/usr/bin/env python3
"""Start both local development servers: python dev.py. Ctrl+C stops both."""

import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parent


def load_local_environment(path, environ):
    """Load the private local settings file using simple shell-style KEY=value lines."""
    path = Path(path)
    if not path.is_file():
        return
    for number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        name, separator, value = line.partition("=")
        name = name.strip()
        if not separator or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError(f"Invalid local environment setting on line {number}.")
        try:
            words = shlex.split(value, comments=True, posix=True)
        except ValueError:
            raise ValueError(f"Invalid local environment value on line {number}.") from None
        environ[name] = " ".join(words)


def stop(process):
    if process.poll() is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except ProcessLookupError:
        pass


def main():
    backend_python = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not backend_python.exists() or not (ROOT / "frontend/node_modules").is_dir() or not npm:
        print("Install the app dependencies first; see README.md in the MyAlgo folder.")
        return 1
    for port in (8000, 5173):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                print(f"Port {port} is already in use. Stop the other server and try again.")
                return 1
    environment = os.environ.copy()
    try:
        load_local_environment(ROOT / "deploy" / "local.env", environment)
    except (OSError, ValueError) as error:
        print(f"Could not load deploy/local.env: {error}", file=sys.stderr, flush=True)
        return 1
    environment["MYALGO_ALLOW_LOCAL_SETUP"] = "1"
    children = []

    def interrupted(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupted)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, interrupted)
    print("\nStarting MyAlgo", flush=True)
    print("Website:  http://127.0.0.1:5173\nAdmin:    http://127.0.0.1:5173/admin", flush=True)
    print("Backend:  http://127.0.0.1:8000", flush=True)
    print("Both servers reload on code changes. Ctrl+C stops both.\n", flush=True)
    try:
        children.append(subprocess.Popen(
            [str(backend_python), "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1",
             "--port", "8000", "--reload", "--reload-dir", str(ROOT / "backend"), "--no-access-log"],
            cwd=ROOT, env=environment, start_new_session=os.name == "posix"))
        children.append(subprocess.Popen([npm, "run", "dev"], cwd=ROOT / "frontend",
                                         env=environment, start_new_session=os.name == "posix"))
        while True:
            for child in children:
                if child.poll() is not None:
                    print("A development server stopped. See its message above.", flush=True)
                    return child.returncode or 1
            time.sleep(.4)
    except KeyboardInterrupt:
        print("\nStopping both development servers...", flush=True)
        return 0
    finally:
        for child in reversed(children):
            stop(child)


if __name__ == "__main__":
    sys.exit(main())

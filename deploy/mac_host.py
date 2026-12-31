#!/usr/bin/env python3
"""Run the production app on this Mac, optionally with its named tunnel."""

import argparse
import errno
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dev import load_local_environment, stop


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-only", action="store_true", help="Run without opening the tunnel")
    args = parser.parse_args()
    environment = os.environ.copy()
    try:
        load_local_environment(ROOT / "deploy/local.env", environment)
        load_local_environment(ROOT / "deploy/mac.env", environment)
    except (ValueError, OSError):
        print("Check the settings in deploy/local.env and deploy/mac.env.", file=sys.stderr)
        return 1
    if not environment.get("PUBLIC_APP_URL", "").startswith("https://"):
        print("Set PUBLIC_APP_URL in deploy/mac.env first.", file=sys.stderr)
        return 1
    environment["MYALGO_ALLOW_LOCAL_SETUP"] = "0"
    python = ROOT / ".venv/bin/python"
    cloudflared = ROOT / ".hosting/bin/cloudflared"
    config = ROOT / ".hosting/cloudflared/config.yml"
    if not python.is_file() or not (ROOT / "frontend/dist/index.html").is_file():
        print("Install dependencies and build the website first.", file=sys.stderr)
        return 1
    if not args.local_only and (not cloudflared.is_file() or not config.is_file()):
        print("Finish the named tunnel setup first; see deploy/MAC-HOSTING.md.", file=sys.stderr)
        return 1
    with socket.socket() as probe:
        # A recently stopped server may leave connections in TIME_WAIT.
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", 8000))
        except OSError as error:
            message = ("Port 8000 is in use. Stop the local development app first."
                       if error.errno == errno.EADDRINUSE else "macOS did not allow the website to open its local port.")
            print(message, file=sys.stderr)
            return 1
    children = []

    def interrupted(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)
    try:
        children.append(subprocess.Popen([
            str(python), "-m", "uvicorn", "deploy.mac_app:app",
            "--host", "127.0.0.1", "--port", "8000", "--workers", "1",
            "--no-access-log", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1",
        ], cwd=ROOT, env=environment, start_new_session=True))
        ready = False
        for attempt in range(100):
            if children[0].poll() is not None:
                return children[0].returncode or 1
            try:
                with urlopen("http://127.0.0.1:8000/api/health", timeout=1) as response:
                    ready = response.status == 200
                if ready:
                    break
            except OSError:
                time.sleep(.2)
        if not ready:
            print("The website did not become ready.", file=sys.stderr)
            return 1
        if not args.local_only:
            children.append(subprocess.Popen([
                str(cloudflared), "--no-autoupdate", "tunnel", "--config", str(config), "run",
            ], cwd=ROOT, env=environment, start_new_session=True))
        # Prevent idle system sleep while hosting; display sleep is still allowed.
        children.append(subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())],
                                         start_new_session=True))
        print("Spicy Pips is running. Close the lid or shut down the Mac and hosting stops.", flush=True)
        while True:
            for child in children:
                if child.poll() is not None:
                    return child.returncode or 1
            time.sleep(.5)
    except KeyboardInterrupt:
        return 0
    finally:
        for child in reversed(children):
            stop(child)


if __name__ == "__main__":
    sys.exit(main())

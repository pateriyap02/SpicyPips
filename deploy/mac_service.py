#!/usr/bin/env python3
"""Install, stop, or inspect the current user's Spicy Pips login service."""

import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
LABEL = "com.spicypips.host"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "stop", "status"))
    action = parser.parse_args().action
    domain = f"gui/{os.getuid()}"
    target = f"{domain}/{LABEL}"
    plist = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
    if action == "status":
        return subprocess.call(["launchctl", "print", target])
    if action == "stop":
        # A disabled agent stays stopped after login until reinstalled.
        subprocess.run(["launchctl", "disable", target], check=True)
        subprocess.run(["launchctl", "bootout", target], check=False)
        print("Spicy Pips hosting stopped and automatic login start disabled.")
        return 0
    if not (ROOT / ".hosting/cloudflared/config.yml").is_file():
        print("Finish the tunnel setup before installing the service.", file=sys.stderr)
        return 1
    logs = ROOT / ".hosting/logs"
    logs.mkdir(parents=True, exist_ok=True)
    plist.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "Label": LABEL,
        "ProgramArguments": [str(ROOT / ".venv/bin/python"), str(ROOT / "deploy/mac_host.py")],
        "WorkingDirectory": str(ROOT),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 15,
        "StandardOutPath": str(logs / "hosting.out.log"),
        "StandardErrorPath": str(logs / "hosting.err.log"),
        "EnvironmentVariables": {"PYTHONUNBUFFERED": "1", "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"},
    }
    with plist.open("wb") as stream:
        plistlib.dump(data, stream)
    plist.chmod(0o600)
    removed = subprocess.run(["launchctl", "bootout", target], capture_output=True)
    if removed.returncode == 0:
        # launchd can return before teardown finishes. Wait until the old job
        # disappears before registering its replacement.
        for attempt in range(100):
            if subprocess.run(["launchctl", "print", target], capture_output=True).returncode:
                break
            time.sleep(.1)
    subprocess.run(["launchctl", "enable", target], check=True)
    for attempt in range(20):
        started = subprocess.run(["launchctl", "bootstrap", domain, str(plist)], capture_output=True)
        if started.returncode == 0:
            break
        # Code 5 can mean launchd is still removing the previous registration.
        if started.returncode != 5 or attempt == 19:
            print(started.stderr.decode(errors="replace"), file=sys.stderr)
            return started.returncode
        time.sleep(.5)
    print("Spicy Pips starts now and whenever you log in to this Mac.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

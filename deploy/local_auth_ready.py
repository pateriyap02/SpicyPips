#!/usr/bin/env python3
"""Exit successfully only when the local API reflects its configured auth mode."""

import json
import os
import sys
from urllib.request import urlopen


def main():
    mode = os.environ.get("MYALGO_USER_AUTH", "auto")
    google_enabled = os.environ.get("MYALGO_GOOGLE_LOGIN") == "1"
    if mode == "auto" and not google_enabled:
        return 0

    try:
        with urlopen("http://127.0.0.1:8000/api/user/config", timeout=3) as response:
            config = json.load(response)
    except Exception:
        return 1

    expected_provider = "supabase" if mode == "supabase" or google_enabled else "local"
    if config.get("provider") != expected_provider:
        return 1
    if config.get("google_enabled") is not google_enabled:
        return 1
    if expected_provider == "supabase":
        url = os.environ.get("SUPABASE_URL", "").rstrip("/")
        key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
        if (not url.startswith("https://") or not key.startswith("sb_publishable_")
                or not config.get("configured") or (config.get("url") or "").rstrip("/") != url
                or config.get("publishable_key") != key):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

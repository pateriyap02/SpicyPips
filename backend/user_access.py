"""Verify customer identities with Supabase; never infer admin from user metadata."""
import hashlib
import os
import threading
import time
import uuid
from urllib.parse import urlsplit

import requests
from fastapi import HTTPException


class UserAccess:
    def __init__(self):
        self.url = os.environ.get("SUPABASE_URL", "").rstrip("/")
        self.key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
        self.cache = {}
        self.lock = threading.Lock()
        if self.url and (urlsplit(self.url).scheme != "https" or not urlsplit(self.url).netloc):
            raise ValueError("SUPABASE_URL must be an HTTPS project URL.")
        if self.key.startswith("sb_secret_") or self.key.startswith("eyJ"):
            # Only the new publishable key is exposed to the browser; never a
            # secret or a legacy JWT that might be the service-role credential.
            raise ValueError("Use a Supabase sb_publishable_ key, never a service-role key.")

    def config(self):
        configured = bool(self.url and self.key.startswith("sb_publishable_"))
        return {"configured": configured, "google_enabled": os.environ.get("MYALGO_GOOGLE_LOGIN") == "1", "url": self.url if configured else None,
                "publishable_key": self.key if configured else None}

    def identity(self, request):
        if not self.config()["configured"]:
            return None
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer ") or not 1 < len(header) < 8192:
            return None
        token = header[7:]
        digest = hashlib.sha256(token.encode()).hexdigest()
        now = time.monotonic()
        with self.lock:
            cached = self.cache.get(digest)
            if cached and cached[0] > now:
                return cached[1]
        try:
            response = requests.get(self.url + "/auth/v1/user", headers={"apikey": self.key, "Authorization": "Bearer " + token}, timeout=10)
            if response.status_code == 401 or response.status_code == 403:
                return None
            response.raise_for_status()
            data = response.json()
            identifier = str(uuid.UUID(data["id"]))
            app_metadata = data.get("app_metadata") if isinstance(data.get("app_metadata"), dict) else {}
            providers = set(app_metadata.get("providers") or [])
            if app_metadata.get("provider"):
                providers.add(app_metadata["provider"])
            identities = data.get("identities") if isinstance(data.get("identities"), list) else []
            providers.update(identity.get("provider") for identity in identities if isinstance(identity, dict) and identity.get("provider"))
            profile_metadata = data.get("user_metadata") if isinstance(data.get("user_metadata"), dict) else {}
            display_name = next((profile_metadata.get(field) for field in ("full_name", "name", "display_name")
                                 if isinstance(profile_metadata.get(field), str) and profile_metadata.get(field).strip()), None)
            display_name = display_name.strip()[:80] if display_name else None
            avatar_url = next((profile_metadata.get(field) for field in ("avatar_url", "picture")
                               if isinstance(profile_metadata.get(field), str)), None)
        except (requests.RequestException, ValueError, KeyError, TypeError):
            raise HTTPException(503, "User sign-in is temporarily unavailable. Please try again.") from None
        identity = {"id": identifier, "email": data.get("email"), "role": "user",
                    "email_verified": bool(data.get("email_confirmed_at") or data.get("confirmed_at")),
                    # These values are display hints only; never use provider metadata for authorization.
                    "display_name": display_name, "avatar_url": avatar_url,
                    "providers": sorted(providers)}
        with self.lock:
            if len(self.cache) >= 1000:
                self.cache.clear()
            self.cache[digest] = (now + 20, identity)
        return identity

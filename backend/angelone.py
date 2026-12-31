"""Optional Angel One SmartAPI credentials, stored only on this machine.

The user enters their own API key, client code, PIN and TOTP secret in the
settings panel. They are saved to a local JSON file (chmod 600, gitignored)
or read from ANGELONE_* environment variables, and are sent only to Angel
One's login endpoint when the user clicks Connect. No orders are placed.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import struct
import time
import urllib.request
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, SecretStr

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = PROJECT_ROOT / ".angelone_credentials.json"
LOGIN_URL = "https://apiconnect.angelone.in/rest/auth/angelbroking/user/v1/loginByPassword"
FIELDS = ("api_key", "client_code", "pin", "totp_secret")
ENV = {"api_key": "ANGELONE_API_KEY", "client_code": "ANGELONE_CLIENT_CODE",
       "pin": "ANGELONE_PIN", "totp_secret": "ANGELONE_TOTP_SECRET"}


def totp_now(secret: str, at: float | None = None) -> str:
    key = base64.b32decode(secret.replace(" ", "").upper() + "=" * (-len(secret.replace(" ", "")) % 8))
    counter = int((at or time.time()) // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{code:06d}"


class CredentialsIn(BaseModel):
    api_key: SecretStr
    client_code: str
    pin: SecretStr
    totp_secret: SecretStr


class AngelOneStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(os.environ.get("ANGELONE_CREDENTIALS_PATH", str(path or DEFAULT_PATH))).expanduser()
        self.session: dict | None = None

    def load(self) -> dict:
        env = {f: os.environ.get(ENV[f], "") for f in FIELDS}
        if all(env.values()):
            return env
        try:
            data = json.loads(self.path.read_text())
            return {f: str(data.get(f, "")) for f in FIELDS}
        except (OSError, ValueError):
            return {f: "" for f in FIELDS}

    def save(self, creds: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(creds))
        tmp.chmod(0o600)
        tmp.replace(self.path)

    def clear(self) -> None:
        self.session = None
        self.path.unlink(missing_ok=True)

    def status(self) -> dict:
        creds = self.load()
        return {"configured": all(creds.values()),
                "client_code": creds["client_code"] or None,
                "connected": bool(self.session)}

    def connect(self) -> dict:
        creds = self.load()
        if not all(creds.values()):
            raise HTTPException(400, "Add your Angel One API key, client code, PIN and TOTP secret first.")
        try:
            otp = totp_now(creds["totp_secret"])
        except Exception:
            raise HTTPException(400, "The TOTP secret does not look valid. Copy it again from Angel One.") from None
        body = json.dumps({"clientcode": creds["client_code"], "password": creds["pin"], "totp": otp}).encode()
        request = urllib.request.Request(LOGIN_URL, data=body, method="POST", headers={
            "Content-Type": "application/json", "Accept": "application/json",
            "X-UserType": "USER", "X-SourceID": "WEB", "X-ClientLocalIP": "127.0.0.1",
            "X-ClientPublicIP": "127.0.0.1", "X-MACAddress": "00:00:00:00:00:00",
            "X-PrivateKey": creds["api_key"]})
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                data = json.loads(response.read())
        except Exception:
            raise HTTPException(503, "Angel One is unreachable right now. Try again shortly.") from None
        if not data.get("status"):
            raise HTTPException(401, "Angel One rejected these credentials. Check the key, client code, PIN and TOTP secret.")
        self.session = {"jwt": data["data"]["jwtToken"], "feed": data["data"].get("feedToken")}
        return self.status()


def install_angelone(app, store: AngelOneStore | None = None) -> AngelOneStore:
    store = store or AngelOneStore()
    router = APIRouter(prefix="/api/angelone")

    @router.get("/status")
    def status():
        return store.status()

    @router.post("/credentials")
    def save_credentials(payload: CredentialsIn):
        creds = {"api_key": payload.api_key.get_secret_value().strip(),
                 "client_code": payload.client_code.strip(),
                 "pin": payload.pin.get_secret_value().strip(),
                 "totp_secret": payload.totp_secret.get_secret_value().strip()}
        if not all(creds.values()):
            raise HTTPException(400, "All four fields are required.")
        store.save(creds)
        return store.status()

    @router.post("/connect")
    def connect():
        return store.connect()

    @router.delete("/credentials")
    def delete_credentials():
        store.clear()
        return store.status()

    app.include_router(router)
    app.state.angelone = store
    return store

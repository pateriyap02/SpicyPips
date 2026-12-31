"""One owner, persistent opaque sessions, and a closed-by-default admin boundary."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import hmac
import ipaddress
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from backend.login_flow import StartLoginRequest
from backend.db_migrations import migrate_database

COOKIE = "myalgo_admin"
SESSION_SECONDS = 12 * 60 * 60


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def email_address(cls, value):
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter an email address.")
        return value


class AdminAccess:
    def __init__(self, path: Path, *, allow_setup=False, secure=True, clock=time.time, kite_loader=None):
        self.path, self.allow_setup, self.secure, self.clock = path, allow_setup, secure, clock
        self.kite_loader = kite_loader
        self._schema_lock = threading.Lock()
        self._schema_ready = False

    def ensure_migrated(self):
        with self._schema_lock:
            if not self._schema_ready:
                migrate_database(self.path, "admin")
                self._schema_ready = True

    @contextmanager
    def database(self):
        self.ensure_migrated()
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        connection = sqlite3.connect(self.path, timeout=15)
        try:
            os.chmod(self.path, 0o600)
            yield connection
            connection.commit()
        finally:
            connection.close()

    @staticmethod
    def password_hash(password, salt):
        return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=32768, r=8,
                              p=3, maxmem=64 * 1024 * 1024).hex()

    def configured(self):
        with self.database() as db:
            return db.execute("SELECT 1 FROM owner").fetchone() is not None

    def setup_allowed(self, request):
        try:
            return self.allow_setup and ipaddress.ip_address(request.client.host).is_loopback
        except (ValueError, AttributeError):
            return False

    def create_owner(self, credentials):
        password = credentials.password.get_secret_value()
        if len(password) < 12:
            raise HTTPException(422, "Use a password with at least 12 characters.")
        salt = secrets.token_hex(16)
        digest = self.password_hash(password, salt)
        with self.database() as db:
            try:
                db.execute("INSERT INTO owner VALUES (1, ?, ?, ?)", (credentials.email, salt, digest))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "The administrator is already configured.") from None

    def reserve_attempt(self, client):
        now = self.clock()
        scope = hashlib.sha256(client.encode()).hexdigest()
        with self.database() as db:
            # Shared across password and Kite login, and across backend workers.
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM attempts WHERE at < ?", (now - 300,))
            count = db.execute("SELECT COUNT(*) FROM attempts WHERE scope=?", (scope,)).fetchone()[0]
            total = db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
            if count >= 5 or total >= 50:
                raise HTTPException(429, "Too many attempts. Try again in five minutes.")
            db.execute("INSERT INTO attempts VALUES (?, ?)", (scope, now))
        return scope

    def clear_attempts(self, scope):
        with self.database() as db:
            db.execute("DELETE FROM attempts WHERE scope=?", (scope,))

    def authenticate(self, credentials, client):
        scope = self.reserve_attempt(client)
        with self.database() as db:
            row = db.execute("SELECT email, salt, password_hash FROM owner").fetchone()
        salt = row[1] if row else "0" * 32
        digest = self.password_hash(credentials.password.get_secret_value(), salt)
        if not row or not hmac.compare_digest(digest, row[2]) or not hmac.compare_digest(credentials.email.encode(), row[0].encode()):
            raise HTTPException(401, "The administrator email or password is incorrect.")
        self.clear_attempts(scope)
        return row[0]

    def kite_credentials(self):
        try:
            credentials = self.kite_loader() if self.kite_loader else None
            if not isinstance(credentials, dict):
                return None
            if not all(isinstance(credentials.get(field), str) and re.fullmatch(r"[A-Za-z0-9]{1,128}", credentials[field]) for field in ("api_key", "api_secret")):
                return None
            return credentials
        except Exception:
            # Never return filenames, parser errors, or credential values.
            return None

    @staticmethod
    def kite_principal(credentials):
        fingerprint = hashlib.sha256((credentials["api_key"] + "\0" + credentials["api_secret"]).encode()).hexdigest()
        return "kite:" + fingerprint

    def authenticate_kite(self, credentials, client):
        scope = self.reserve_attempt(client)
        trusted = self.kite_credentials()
        if trusted is None:
            raise HTTPException(503, "Administrator Kite credentials have not been configured on this server. Use the owner-account sign-in or contact the administrator.")
        # Only the server-pinned pair grants access. A visitor's own Kite app
        # cannot turn that visitor into the MyAlgo administrator.
        key_matches = hmac.compare_digest(credentials.api_key.encode(), trusted["api_key"].encode())
        secret_matches = hmac.compare_digest(credentials.api_secret.get_secret_value().encode(), trusted["api_secret"].encode())
        if not (key_matches and secret_matches):
            raise HTTPException(401, "The administrator API key or API secret is incorrect.")
        self.clear_attempts(scope)
        return self.kite_principal(trusted)

    def issue(self, response, principal="password"):
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.database() as db:
            db.execute("DELETE FROM sessions WHERE expires <= ?", (self.clock(),))
            db.execute("INSERT INTO sessions (digest, expires, principal) VALUES (?, ?, ?)", (hashlib.sha256(token.encode()).hexdigest(), self.clock() + SESSION_SECONDS, principal))
            if principal.startswith("kite:"):
                db.execute("INSERT INTO market_gate VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET session_digest=excluded.session_digest", (digest,))
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                            secure=self.secure, samesite="lax", path="/")

    def market_api_key(self):
        trusted = self.kite_credentials()
        if trusted is None:
            return None
        with self.database() as db:
            row = db.execute("SELECT sessions.principal FROM market_gate JOIN sessions ON sessions.digest=market_gate.session_digest WHERE market_gate.id=1 AND sessions.expires>?", (self.clock(),)).fetchone()
        # A broker session file or an email/password administrator login cannot
        # open this gate. It is bound to the latest explicit API-pair login.
        if row and hmac.compare_digest(row[0], self.kite_principal(trusted)):
            return trusted["api_key"]
        return None

    def identity(self, request):
        token = request.cookies.get(COOKIE, "")
        if not token or len(token) > 128:
            return None
        with self.database() as db:
            row = db.execute("SELECT principal FROM sessions WHERE digest=? AND expires>?",
                             (hashlib.sha256(token.encode()).hexdigest(), self.clock())).fetchone()
            if row and row[0] == "password":
                owner = db.execute("SELECT email FROM owner").fetchone()
                return {"email": owner[0], "role": "admin"} if owner else None
        if row and row[0].startswith("kite:"):
            trusted = self.kite_credentials()
            if trusted and hmac.compare_digest(row[0], self.kite_principal(trusted)):
                return {"email": None, "display_name": "Kite administrator", "role": "admin", "auth_method": "kite"}
        return None

    def logout(self, request, response):
        digest = hashlib.sha256(request.cookies.get(COOKIE, "").encode()).hexdigest()
        with self.database() as db:
            db.execute("DELETE FROM sessions WHERE digest=?", (digest,))
            db.execute("DELETE FROM market_gate")
        response.delete_cookie(COOKIE, path="/", secure=self.secure, httponly=True, samesite="lax")


def install_admin(app, access):
    router = APIRouter(prefix="/api/admin")

    @router.get("/session")
    def session(request: Request):
        identity = access.identity(request)
        configured = access.configured()
        return {"authenticated": bool(identity), "identity": identity,
                "configured": configured, "setup_available": not configured and access.setup_allowed(request),
                "kite_login_available": access.kite_credentials() is not None}

    @router.post("/setup")
    def setup(credentials: Credentials, request: Request, response: Response):
        if not access.setup_allowed(request):
            raise HTTPException(403, "Owner setup is available only in the local development app. Configure the owner on the server before hosting.")
        access.create_owner(credentials)
        access.issue(response)
        return {"authenticated": True, "identity": {"email": credentials.email, "role": "admin"}}

    @router.post("/login")
    def login(credentials: Credentials, request: Request, response: Response):
        email = access.authenticate(credentials, request.client.host)
        access.issue(response)
        return {"authenticated": True, "identity": {"email": email, "role": "admin"}}

    @router.post("/kite-login")
    def kite_login(credentials: StartLoginRequest, request: Request, response: Response):
        principal = access.authenticate_kite(credentials, request.client.host)
        auth = app.state.auth
        saved = auth.store.load()
        # Reuse only a verified session for the submitted API key. Starting a
        # new Kite login leaves the current market connection intact.
        connection = auth.status() if saved and saved.api_key == credentials.api_key else None
        redirect = {}
        if connection is None or connection.state in {"signed_out", "expired"}:
            redirect = app.state.login_flows.begin(credentials, request.headers.get('origin'))
        access.issue(response, principal=principal)
        return {"authenticated": True, "identity": {"role": "admin", "auth_method": "kite"}, **redirect}

    @router.post("/logout")
    def logout(request: Request, response: Response):
        access.logout(request, response)
        return {"authenticated": False}

    app.include_router(router)


if __name__ == "__main__":
    import getpass
    root = Path(__file__).resolve().parent.parent
    path = Path(os.environ.get("MYALGO_ADMIN_DB", str(root / ".myalgo_admin/access.sqlite3")))
    access = AdminAccess(path)
    if access.configured():
        raise SystemExit("An owner is already configured. No changes made.")
    email = input("Administrator email: ").strip()
    password = getpass.getpass("New password (at least 12 characters): ")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords do not match. No changes made.")
    access.create_owner(Credentials(email=email, password=password))
    print("Administrator created. Sign in at /admin.")

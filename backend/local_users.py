"""Built-in customer accounts and private workspaces, independent of broker/admin login."""
from __future__ import annotations

from contextlib import contextmanager
import datetime as dt
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time
import threading
import uuid

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.admin_access import Credentials, AdminAccess
from backend.db_migrations import migrate_database

COOKIE = "myalgo_user"
SESSION_SECONDS = 7 * 24 * 60 * 60


class Signup(Credentials):
    display_name: str = Field(min_length=1, max_length=80)

    @field_validator("display_name")
    @classmethod
    def name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Enter your name.")
        return value

    @field_validator("password")
    @classmethod
    def strong_password(cls, value):
        if len(value.get_secret_value()) < 12:
            raise ValueError("Use at least 12 characters.")
        return value


class Workspace(BaseModel):
    model_config = ConfigDict(extra="forbid")
    watchlist: list[str] = Field(default_factory=list, max_length=1000)
    preferences: dict[str, str] = Field(default_factory=lambda: {"sort": "recent"}, max_length=1)

    @field_validator("watchlist")
    @classmethod
    def symbols(cls, value):
        import re
        if not all(re.fullmatch(r"[A-Z0-9&_.-]{1,40}", item) for item in value):
            raise ValueError("Use valid stock symbols.")
        return list(dict.fromkeys(value))

    @field_validator("preferences")
    @classmethod
    def settings(cls, value):
        if set(value) - {"sort"} or value.get("sort", "recent") not in {"recent", "az", "change", "volume"}:
            raise ValueError("Choose a valid sort order.")
        return {"sort": value.get("sort", "recent")}


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=160)


class LocalUsers:
    def __init__(self, path: Path, *, secure=False, clock=time.time):
        self.path, self.secure, self.clock = path, secure, clock
        self._schema_lock = threading.Lock()
        self._schema_ready = False

    def ensure_migrated(self):
        with self._schema_lock:
            if not self._schema_ready:
                migrate_database(self.path, "users")
                self._schema_ready = True

    @contextmanager
    def database(self):
        self.ensure_migrated()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.path.parent, 0o700)
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            os.chmod(self.path, 0o600)
            db.execute("PRAGMA foreign_keys=ON")
            yield db
            db.commit()
        finally:
            db.close()

    def has_accounts(self):
        if not self.path.exists():
            return False
        with self.database() as db:
            return db.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None

    def reserve(self, kind, client, email):
        now = self.clock()
        ip_scope = hashlib.sha256(client.encode()).hexdigest()
        email_scope = hashlib.sha256(email.encode()).hexdigest()
        seconds, limit = (3600, 10) if kind == "signup" else (300, 10)
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM attempts WHERE at<?", (now - 3600,))
            for scope, maximum in (("ip:" + ip_scope, limit), ("email:" + email_scope, 10)):
                count = db.execute("SELECT COUNT(*) FROM attempts WHERE kind=? AND scope=? AND at>?", (kind, scope, now - seconds)).fetchone()[0]
                if count >= maximum:
                    raise HTTPException(429, "Too many attempts. Please try again later.")
            total = db.execute("SELECT COUNT(*) FROM attempts WHERE kind=? AND at>?", (kind, now - seconds)).fetchone()[0]
            if total >= (200 if kind == "signup" else 100):
                raise HTTPException(429, "Sign-in is busy. Please try again later.")
            db.executemany("INSERT INTO attempts VALUES (?, ?, ?)", [(kind, "ip:" + ip_scope, now), (kind, "email:" + email_scope, now)])

    @staticmethod
    def public_user(row):
        return {"id": row["id"], "email": row["email"], "display_name": row["display_name"], "role": "user"}

    def signup(self, credentials, client):
        self.reserve("signup", client, credentials.email)
        salt = secrets.token_hex(16)
        digest = AdminAccess.password_hash(credentials.password.get_secret_value(), salt)
        identifier = str(uuid.uuid4())
        with self.database() as db:
            try:
                db.execute("INSERT INTO users VALUES (?, ?, ?, ?, ?, ?)", (identifier, credentials.email, credentials.display_name, salt, digest, self.timestamp()))
                db.execute("INSERT INTO workspaces VALUES (?, ?, ?)", (identifier, "[]", '{"sort":"recent"}'))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "An account with this email already exists. Sign in instead.") from None
        return {"id": identifier, "email": credentials.email, "display_name": credentials.display_name, "role": "user"}

    def login(self, credentials, client):
        self.reserve("login", client, credentials.email)
        with self.database() as db:
            row = db.execute("SELECT * FROM users WHERE email=?", (credentials.email,)).fetchone()
        salt = row["salt"] if row else "0" * 32
        digest = AdminAccess.password_hash(credentials.password.get_secret_value(), salt)
        if row is None or not hmac.compare_digest(row["password_hash"], digest):
            raise HTTPException(401, "The email or password is incorrect.")
        return self.public_user(row)

    def issue(self, user, request, response):
        token = secrets.token_urlsafe(32)
        with self.database() as db:
            db.execute("DELETE FROM sessions WHERE expires<=? OR digest=?", (self.clock(), self.digest(request)))
            db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (hashlib.sha256(token.encode()).hexdigest(), user["id"], self.clock() + SESSION_SECONDS))
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, secure=self.secure, samesite="lax", path="/")

    @staticmethod
    def digest(request):
        return hashlib.sha256(request.cookies.get(COOKIE, "").encode()).hexdigest()

    def identity(self, request):
        token = request.cookies.get(COOKIE, "")
        if not token or len(token) > 128:
            return None
        with self.database() as db:
            row = db.execute("SELECT users.id, users.email, users.display_name FROM sessions JOIN users ON users.id=sessions.user_id WHERE digest=? AND expires>?", (self.digest(request), self.clock())).fetchone()
        return self.public_user(row) if row else None

    def require_user(self, request):
        user = self.identity(request)
        if not user:
            raise HTTPException(401, "Your session has ended. Sign in again.")
        expected_user = request.headers.get("x-myalgo-user")
        if expected_user and expected_user != user["id"]:
            raise HTTPException(403, "The active account changed. Reload your workspace before saving.")
        return user

    def logout(self, request, response):
        with self.database() as db:
            db.execute("DELETE FROM sessions WHERE digest=?", (self.digest(request),))
        response.delete_cookie(COOKIE, httponly=True, secure=self.secure, samesite="lax", path="/")

    def timestamp(self):
        return dt.datetime.fromtimestamp(self.clock(), dt.timezone.utc).isoformat()

    def workspace(self, user_id):
        with self.database() as db:
            row = db.execute("SELECT watchlist, preferences FROM workspaces WHERE user_id=?", (user_id,)).fetchone()
        return {"watchlist": json.loads(row["watchlist"]), "preferences": json.loads(row["preferences"])}

    def save_workspace(self, user_id, workspace):
        with self.database() as db:
            db.execute("UPDATE workspaces SET watchlist=?, preferences=? WHERE user_id=?", (json.dumps(workspace.watchlist), json.dumps(workspace.preferences), user_id))
        return workspace.model_dump()

    def reports(self, user_id):
        with self.database() as db:
            return [dict(row) for row in db.execute("SELECT id,title,created_at FROM reports WHERE user_id=? ORDER BY created_at DESC, rowid DESC LIMIT 50", (user_id,))]

    def migration_snapshot(self, verified_email):
        """Return one legacy workspace only for its exact verified email owner."""
        if not verified_email:
            return None
        with self.database() as db:
            account = db.execute("SELECT id FROM users WHERE lower(email)=lower(?)", (verified_email.strip(),)).fetchone()
            if account is None:
                return None
            user_id = account["id"]
            workspace = db.execute("SELECT watchlist,preferences FROM workspaces WHERE user_id=?", (user_id,)).fetchone()
            report_rows = db.execute("SELECT id,title,snapshot,created_at FROM reports WHERE user_id=? ORDER BY created_at,rowid", (user_id,)).fetchall()
        if workspace is None:
            raise HTTPException(409, "The existing workspace needs administrator review before it can be moved.")
        try:
            value = Workspace(watchlist=json.loads(workspace["watchlist"]), preferences=json.loads(workspace["preferences"]))
            reports = [{**dict(row), "snapshot": json.loads(row["snapshot"])} for row in report_rows]
        except (ValueError, TypeError, KeyError):
            raise HTTPException(409, "The existing workspace needs administrator review before it can be moved.") from None
        return {"workspace": value.model_dump(), "reports": reports}

    def account_id_for_verified_email(self, verified_email):
        if not verified_email:
            return None
        with self.database() as db:
            row = db.execute("SELECT id FROM users WHERE lower(email)=lower(?)", (verified_email.strip(),)).fetchone()
        return row["id"] if row else None

    def save_report(self, user_id, title, snapshot):
        identifier = str(uuid.uuid4())
        with self.database() as db:
            db.execute("INSERT INTO reports VALUES (?, ?, ?, ?, ?)", (identifier, user_id, title, json.dumps(snapshot), self.timestamp()))
        return {"id": identifier}

    def report(self, user_id, identifier):
        with self.database() as db:
            row = db.execute("SELECT id,title,snapshot,created_at FROM reports WHERE user_id=? AND id=?", (user_id, identifier)).fetchone()
        if row is None:
            raise HTTPException(404, "Saved report not found.")
        return {**dict(row), "snapshot": json.loads(row["snapshot"])}

    def delete_report(self, user_id, identifier):
        with self.database() as db:
            cursor = db.execute("DELETE FROM reports WHERE user_id=? AND id=?", (user_id, identifier))
            if not cursor.rowcount:
                raise HTTPException(404, "Saved report not found.")


def install_local_users(app, users, enabled, availability):
    router = APIRouter(prefix="/api/users")

    def check_enabled():
        if not enabled():
            raise HTTPException(404, "Built-in account login is not enabled on this installation.")

    @router.get("/session")
    def session(request: Request):
        check_enabled()
        readiness = availability()
        user = users.identity(request)
        return {"authenticated": bool(user), "user": user, "terminal_available": readiness["available"], "message": readiness["message"]}

    @router.post("/signup", status_code=201)
    def signup(credentials: Signup, request: Request, response: Response):
        check_enabled()
        user = users.signup(credentials, request.client.host)
        users.issue(user, request, response)
        return {"authenticated": True, "user": user}

    @router.post("/login")
    def login(credentials: Credentials, request: Request, response: Response):
        check_enabled()
        user = users.login(credentials, request.client.host)
        users.issue(user, request, response)
        return {"authenticated": True, "user": user}

    @router.post("/logout")
    def logout(request: Request, response: Response):
        check_enabled()
        users.logout(request, response)
        return {"authenticated": False, "user": None}

    @router.get("/workspace")
    def workspace(request: Request):
        check_enabled()
        return users.workspace(users.require_user(request)["id"])

    @router.post("/workspace")
    def save_workspace(value: Workspace, request: Request):
        check_enabled()
        return users.save_workspace(users.require_user(request)["id"], value)

    @router.get("/reports")
    def reports(request: Request):
        check_enabled()
        return {"reports": users.reports(users.require_user(request)["id"])}

    @router.post("/reports", status_code=201)
    def save_report(value: ReportRequest, request: Request):
        check_enabled()
        user = users.require_user(request)
        market = app.state.terminal.snapshot()
        snapshot = {"summary": market["summary"], "signals": market["signals"], "watchlist": users.workspace(user["id"])["watchlist"]}
        return users.save_report(user["id"], value.title, snapshot)

    @router.get("/reports/{identifier}")
    def report(identifier: str, request: Request):
        check_enabled()
        return users.report(users.require_user(request)["id"], identifier)

    @router.post("/reports/{identifier}/delete")
    def delete_report(identifier: str, request: Request):
        check_enabled()
        users.delete_report(users.require_user(request)["id"], identifier)
        return {"deleted": True}

    app.include_router(router)


def install_local_data_migration(app, local_users):
    """Expose legacy data only after Supabase verifies a Google-owned email."""
    router = APIRouter(prefix="/api/user")

    @router.get("/local-migration")
    def local_migration(request: Request):
        identity = app.state.users.identity(request)
        if identity is None:
            raise HTTPException(401, "Sign in with Google to check for an existing workspace.")
        if "google" not in identity.get("providers", []):
            raise HTTPException(403, "Only a Google-verified account can move a matching local workspace.")
        if not identity.get("email_verified"):
            raise HTTPException(403, "Google must confirm the email address before a matching workspace can be moved.")
        snapshot = local_users.migration_snapshot(identity.get("email"))
        if snapshot is None:
            # An unrelated account is not a sign-in problem for this user.
            # Do not reveal whether other local users exist on the server.
            return {"status": "no_matching_local_account"}
        return {"status": "migration_available", **snapshot}

    @router.post("/local-migration/complete")
    def complete_local_migration(request: Request):
        identity = app.state.users.identity(request)
        if identity is None:
            raise HTTPException(401, "Sign in with Google to finish moving your workspace.")
        if "google" not in identity.get("providers", []) or not identity.get("email_verified"):
            raise HTTPException(403, "Only a Google-verified account can finish moving a matching local workspace.")
        local_id = local_users.account_id_for_verified_email(identity.get("email"))
        moved = app.state.backtests.transfer_user_jobs(local_id, identity["id"]) if local_id else 0
        return {"historical_analyses_moved": moved}

    app.include_router(router)

"""FastAPI + official Kite Connect SDK. The broker token stays on this server."""

from __future__ import annotations

import datetime as dt
import asyncio
from contextlib import asynccontextmanager, suppress
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from dataclasses import dataclass
from typing import Callable, Literal
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from kiteconnect import KiteConnect
from kiteconnect import exceptions as kite_errors
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from requests.exceptions import RequestException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.middleware.gzip import GZipMiddleware
from backend.http_security import RequestBodyLimit, browser_policy


PROJECT_ROOT = Path(__file__).resolve().parent.parent
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
DEFAULT_SESSION_PATH = PROJECT_ROOT / "kite_session.json"
DEFAULT_ORIGINS = ("http://127.0.0.1:5173", "http://localhost:5173")


def administrator_kite_credentials():
    """Resolve the owner-pinned app pair on the server, never browser defaults."""
    key = os.environ.get("MYALGO_ADMIN_KITE_API_KEY", "")
    secret = os.environ.get("MYALGO_ADMIN_KITE_API_SECRET", "")
    if key or secret:
        return {"api_key": key, "api_secret": secret}
    explicit_path = os.environ.get("MYALGO_ADMIN_KITE_CREDENTIALS_PATH")
    # Hosted direct login must be configured deliberately. Local installations
    # can use the existing scanner credentials without another setup step.
    if os.environ.get("PUBLIC_APP_URL") and not explicit_path:
        return None
    from breakout_algo import read_credentials
    return read_credentials(Path(explicit_path) if explicit_path else PROJECT_ROOT / "credentials.rtf")


def current_time() -> dt.datetime:
    return dt.datetime.now(IST)


def next_expiry(now: dt.datetime) -> dt.datetime:
    expiry = now.astimezone(IST).replace(hour=6, minute=0, second=0, microsecond=0)
    return expiry if expiry > now else expiry + dt.timedelta(days=1)


def legacy_api_key() -> str:
    """Resolve the existing scanner session's key entirely on the backend."""
    # This is a migration convenience, not a source of browser form defaults.
    # No credentials-file values are ever returned by an HTTP route.
    from breakout_algo import read_credentials

    return read_credentials(PROJECT_ROOT / "credentials.rtf")["api_key"]


@dataclass(frozen=True, repr=False)
class SavedSession:
    api_key: str
    access_token: str
    created_at: dt.datetime
    expires_at: dt.datetime
    display_name: str = "Kite account"


class SessionStore:
    """Atomic, owner-only disk storage independent of either development server."""

    def __init__(self, path: Path, key_loader: Callable[[], str] = legacy_api_key):
        self.path = path
        self.key_loader = key_loader

    def load(self) -> SavedSession | None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            api_key = data.get("api_key")
            if not api_key:
                api_key = self.key_loader()
            if not isinstance(api_key, str) or not re.fullmatch(r"[A-Za-z0-9]{1,128}", api_key):
                return None
            fingerprint = hashlib.sha256(api_key.encode()).hexdigest()
            if data.get("api_key_id", fingerprint) != fingerprint:
                return None
            token = data["access_token"]
            if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9]{1,256}", token):
                return None
            created = dt.datetime.fromisoformat(data["created_at"])
            expires = dt.datetime.fromisoformat(data["expires_at"])
            if created.tzinfo is None or expires.tzinfo is None or expires <= created:
                return None
            os.chmod(self.path, 0o600)
            name = data.get("display_name", "Kite account")
            return SavedSession(api_key, token, created, expires,
                                name if isinstance(name, str) else "Kite account")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None
        except Exception:
            # A missing/malformed legacy credentials file must not expose its
            # contents or prevent the user from connecting through the form.
            return None

    def save(self, session: SavedSession) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "api_key": session.api_key,
                   "api_key_id": hashlib.sha256(session.api_key.encode()).hexdigest(),
                   "access_token": session.access_token,
                   "created_at": session.created_at.isoformat(),
                   "expires_at": session.expires_at.isoformat(),
                   "display_name": session.display_name}
        fd, temporary = tempfile.mkstemp(prefix=".kite-session-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def discard_if_current(self, session: SavedSession) -> None:
        current = self.load()
        if current and current.access_token == session.access_token:
            self.path.unlink(missing_ok=True)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9]+$")
    api_secret: SecretStr = Field(min_length=1, max_length=128)
    request_token: SecretStr = Field(min_length=1, max_length=2048)

    @field_validator("api_key", mode="before")
    @classmethod
    def trim_key(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("api_secret", "request_token")
    @classmethod
    def validate_secrets(cls, value: SecretStr, info) -> SecretStr:
        text = value.get_secret_value().strip()
        if info.field_name == "request_token" and "request_token=" in text:
            query = parse_qs(urlsplit(text).query)
            if query.get("status", ["success"])[0] != "success":
                raise ValueError("The Kite redirect reports an unsuccessful login.")
            text = query.get("request_token", [""])[0]
        if not re.fullmatch(r"[A-Za-z0-9]{1,128}", text):
            raise ValueError("Enter a valid credential or request token.")
        return SecretStr(text)


class SessionStatus(BaseModel):
    # An explicit allowlist: NEVER return an SDK response or SavedSession.
    model_config = ConfigDict(extra="forbid")
    connected: bool
    state: Literal["connected", "signed_out", "expired", "unavailable"]
    has_saved_session: bool = False
    display_name: str | None = None
    expires_at: dt.datetime | None = None
    message: str


class AuthService:
    def __init__(self, store: SessionStore, client_factory=KiteConnect,
                 clock: Callable[[], dt.datetime] = current_time):
        self.store = store
        self.client_factory = client_factory
        self.clock = clock
        self.lock = threading.RLock()
        self.verified_token = ""
        self.verified_at = 0.0
        self.cached_status: SessionStatus | None = None

    def connected_status(self, session: SavedSession, name: str | None = None) -> SessionStatus:
        return SessionStatus(connected=True, state="connected", has_saved_session=True,
                             display_name=name or session.display_name,
                             expires_at=session.expires_at,
                             message="Your saved Kite session is ready.")

    def login(self, request: LoginRequest) -> SessionStatus:
        with self.lock:
            try:
                kite = self.client_factory(api_key=request.api_key, timeout=10)
                data = kite.generate_session(request.request_token.get_secret_value(),
                                             api_secret=request.api_secret.get_secret_value())
            except (kite_errors.TokenException, kite_errors.InputException):
                raise HTTPException(401, "Kite rejected these credentials or request token. Get a fresh request token and try again.") from None
            except (kite_errors.NetworkException, RequestException):
                raise HTTPException(503, "Kite is temporarily unreachable. Please try again shortly.") from None
            except kite_errors.KiteException:
                raise HTTPException(502, "Kite could not complete the login. Check the app credentials and try a fresh request token.") from None
            if not isinstance(data, dict) or not re.fullmatch(r"[A-Za-z0-9]{1,256}", str(data.get("access_token", ""))):
                raise HTTPException(502, "Kite returned an invalid login response.")
            name = data.get("user_shortname") or data.get("user_name") or "Kite account"
            if not isinstance(name, str):
                name = "Kite account"
            now = self.clock()
            session = SavedSession(request.api_key, data["access_token"], now, next_expiry(now), name)
            try:
                self.store.save(session)
            except OSError:
                raise HTTPException(500, "The backend could not save the login. Check the session-file location and permissions.") from None
            status = self.connected_status(session)
            self.verified_token, self.verified_at = session.access_token, time.monotonic()
            self.cached_status = status
            return status

    def status(self) -> SessionStatus:
        with self.lock:
            session = self.store.load()
            if session is None:
                return SessionStatus(connected=False, state="signed_out", message="Connect your Kite account to get started.")
            if session.expires_at <= self.clock():
                self.store.discard_if_current(session)
                return SessionStatus(connected=False, state="expired", message="Your Kite session has expired. Please log in again.")
            if (session.access_token == self.verified_token and self.cached_status is not None
                    and time.monotonic() - self.verified_at < 30):
                return self.cached_status
            try:
                kite = self.client_factory(api_key=session.api_key, timeout=10)
                kite.set_access_token(session.access_token)
                profile = kite.profile()
            except kite_errors.TokenException:
                self.store.discard_if_current(session)
                return SessionStatus(connected=False, state="expired", message="Kite ended this session. Please log in again.")
            except (kite_errors.KiteException, RequestException):
                # A temporary outage must NEVER destroy a reusable login.
                return SessionStatus(connected=False, state="unavailable", has_saved_session=True,
                                     expires_at=session.expires_at,
                                     message="Kite is temporarily unavailable. Your saved login has been kept; try checking again.")
            name = (profile.get("user_shortname") or profile.get("user_name")
                    if isinstance(profile, dict) else None)
            status = self.connected_status(session, name if isinstance(name, str) else None)
            self.verified_token, self.verified_at = session.access_token, time.monotonic()
            self.cached_status = status
            return status


def create_app(service: AuthService | None = None, *, admin=None) -> FastAPI:
    auth = service or AuthService(SessionStore(
        Path(os.environ.get("KITE_SESSION_PATH", str(DEFAULT_SESSION_PATH))).expanduser().resolve()))
    from backend.login_flow import LoginFlows, install_login_flow
    public_url = os.environ.get("PUBLIC_APP_URL", "").rstrip("/")
    if public_url:
        parsed = urlsplit(public_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username:
            raise ValueError("PUBLIC_APP_URL must be an HTTPS origin, such as https://myalgo.example.")
    flows = LoginFlows(auth, public_url=public_url)
    from backend.admin_access import AdminAccess, install_admin
    from backend.user_access import UserAccess
    from backend.user_profiles import UserProfiles, install_user_profiles
    access = admin or AdminAccess(
        Path(os.environ.get("MYALGO_ADMIN_DB", str(auth.store.path.parent / ".myalgo_admin/access.sqlite3"))),
        allow_setup=os.environ.get("MYALGO_ALLOW_LOCAL_SETUP") == "1" and not public_url,
        secure=bool(public_url), kite_loader=administrator_kite_credentials)
    users = UserAccess()
    from backend.local_users import LocalUsers, install_local_data_migration, install_local_users
    local_users = LocalUsers(Path(os.environ.get("MYALGO_USERS_DB", str(auth.store.path.parent / ".myalgo_users/users.sqlite3"))), secure=bool(public_url))
    profiles = UserProfiles(local_users.path)
    auth_mode = os.environ.get("MYALGO_USER_AUTH", "auto")
    if auth_mode not in {"auto", "local", "supabase"}:
        raise ValueError("MYALGO_USER_AUTH must be auto, local, or supabase.")
    # Auto retains local authentication while local accounts exist. Switching
    # to Supabase keeps the SQLite source in place and enables verified-email
    # workspace migration through the authenticated claim route below.
    local_enabled = auth_mode == "local" or (auth_mode == "auto" and (local_users.has_accounts() or not users.config()["configured"]))

    @asynccontextmanager
    async def lifespan(app):
        # Migrate persistent account databases before the API starts accepting
        # requests; a failed migration keeps the service unhealthy and gated.
        await asyncio.to_thread(access.ensure_migrated)
        await asyncio.to_thread(local_users.ensure_migrated)
        cleanup_task = asyncio.create_task(flows.expiry_loop())
        from backend.high_probability import prescan_loop
        prescan_task = asyncio.create_task(prescan_loop(app)) if service is None else None
        try:
            yield
        finally:
            if prescan_task:
                prescan_task.cancel()
                with suppress(asyncio.CancelledError):
                    await prescan_task
            cleanup_task.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup_task

    app = FastAPI(title="Spicy Pips · Administrative terminal", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    from backend.terminal_access import TerminalAccess
    app.state.terminal_access = TerminalAccess(access, auth)
    app.state.admin = access
    app.state.users = users
    app.state.user_profiles = profiles
    app.state.local_users = local_users
    app.state.auth = auth
    app.state.login_flows = flows
    from backend.angelone import install_angelone
    install_angelone(app)
    origins = [value.strip() for value in os.environ.get("FRONTEND_ORIGINS", ",".join(DEFAULT_ORIGINS)).split(",") if value.strip()]
    if public_url and public_url not in origins:
        origins.append(public_url)
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type", "X-MyAlgo-Account-Scope"])
    app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)
    app.add_middleware(RequestBodyLimit)
    hosts = ["localhost", "127.0.0.1", "[::1]"]
    if public_url:
        hosts.append(urlsplit(public_url).hostname)
    render_hostname = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")
    if render_hostname:
        # The upstream host used by the frontend's external API rewrite is
        # separate from its browser origin. Never trust a forwarded Host value.
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.onrender\.com", render_hostname):
            raise ValueError("RENDER_EXTERNAL_HOSTNAME must be an exact service.onrender.com hostname.")
        hosts.append(render_hostname)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def access_guard(request: Request, call_next):
        path = request.url.path
        origin = request.headers.get("origin")
        callback = request.method == "GET" and path == "/api/auth/callback"
        # These two handlers authenticate an already-authorized, expiring flow.
        # Authorize establishes its cookie on the registered callback host;
        # callback still requires the matching cookie, state, and one-use token.
        login_bridge = request.method == 'GET' and path in {'/api/auth/authorize', '/api/auth/callback'}
        public = path in {"/api/health", "/api/admin/session", "/api/admin/login", "/api/admin/kite-login", "/api/admin/setup", "/api/user/config", "/api/user/availability", "/api/users/session", "/api/users/login", "/api/users/signup", "/api/users/logout"} or (
            request.method == "GET" and (path == "/api/public/market-ticker" or path.startswith("/api/terminal/company-logo/"))
        )
        response = None
        if origin and origin not in origins and not callback:
            response = JSONResponse({"detail": "Spicy Pips does not allow requests from that origin."}, status_code=403)
        elif request.method not in {"GET", "HEAD", "OPTIONS"} and origin not in origins:
            response = JSONResponse({"detail": "Use Spicy Pips to submit this request."}, status_code=403)
        elif path.startswith("/api/") and not public and not login_bridge and request.method != "OPTIONS":
            local_migration_route = path in {"/api/user/local-migration", "/api/user/local-migration/complete"}
            profile_route = path == "/api/user/profile" or path.startswith("/api/user/profile/")
            private_user_route = path.startswith("/api/users/") or local_migration_route or profile_route
            historical_route = path == "/api/backtests" or path.startswith("/api/backtests/")
            demo_route = path == "/api/demo-portfolio" or path.startswith("/api/demo-portfolio/")
            account_scoped_route = demo_route or historical_route
            account_user_scope = account_scoped_route and (request.headers.get('x-myalgo-account-scope') == 'user' or request.headers.get('authorization'))
            owner = None if private_user_route or account_user_scope else await asyncio.to_thread(access.identity, request)
            request.state.account_identity = owner
            if not owner:
                # Customers can read the shared public-market cache, run its
                # single shared scanner, and access only their own analyses.
                # Credentials, screening controls and admin reports stay owner-only.
                market_read = request.method == "GET" and (
                    path in {"/api/terminal", "/api/terminal/export", "/api/terminal/job", "/api/terminal/market-ticker"}
                    or path.startswith("/api/terminal/stocks/"))
                market_action = request.method == "POST" and path == "/api/terminal/refresh"
                customer_market_route = market_read or market_action or historical_route or demo_route
                user = None
                if customer_market_route or private_user_route:
                    try:
                        if local_migration_route or profile_route or (account_scoped_route and request.headers.get('authorization')):
                            user = await asyncio.to_thread(users.identity, request)
                        else:
                            user = await asyncio.to_thread(local_users.identity, request) if local_enabled else None
                            if not user and customer_market_route:
                                user = await asyncio.to_thread(users.identity, request)
                    except HTTPException as exc:
                        response = JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
                if user and user.get("role") != "user":
                    user = None
                if user and customer_market_route and not demo_route:
                    readiness = await asyncio.to_thread(app.state.terminal_access.status)
                    if not readiness["available"]:
                        response = JSONResponse({"detail": readiness["message"], "code": "market_closed"}, status_code=503)
                if user:
                    request.state.account_identity = user
                if not user and response is None:
                    response = JSONResponse({"detail": "Sign in to an authorized Spicy Pips account.", "code": "user_authentication_required" if private_user_route else "authentication_required"}, status_code=401)
        if response is None:
            response = await call_next(request)
        response.headers.update({"Cache-Control": "no-store", "Pragma": "no-cache",
                                 "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                                 "X-Frame-Options": "DENY"})
        if public_url:
            response.headers.setdefault("Content-Security-Policy", browser_policy(users.url))
            response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        cacheable_asset = bool(re.fullmatch(r"/assets/[A-Za-z0-9_.-]+-[A-Za-z0-9_-]+\.(?:js|css|woff2|png|webp|svg)", path))
        public_logo = path.startswith('/api/terminal/company-logo/')
        if request.method == "GET" and response.status_code in {200, 304} and (cacheable_asset or public_logo):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if cacheable_asset else "public, max-age=86400"
            del response.headers["Pragma"]
        if request.method == "GET" and path == "/api/public/market-ticker" and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=15, stale-while-revalidate=30"
            if "Pragma" in response.headers:
                del response.headers["Pragma"]
        return response

    @app.exception_handler(RequestValidationError)
    async def safe_validation_error(request: Request, exc: RequestValidationError):
        # FastAPI's default 422 includes invalid input values. Omit those and
        # the request body so an API secret or pasted redirect is never echoed.
        allowed_fields = {"api_key", "api_secret", "request_token", "signal_days", "limit",
                          "symbol", "years", "quantity", "fee_bps", "slippage_bps", "order_type", "limit_price", "target_price", "stop_loss", "client_order_id",
                          "position_mode", "same_bar_policy", "strategy", "periods", "match_mode", "min_closed_trades", "email", "password", "display_name", "watchlist", "preferences", "title"}
        fields = sorted({str(error["loc"][-1]) for error in exc.errors() if str(error["loc"][-1]) in allowed_fields})
        message = ("Check the stock, whole-number quantity, order type, target, stop loss and limit price." if request.url.path.startswith('/api/demo-portfolio') else
                   "Enter your name, a valid email, and a password with at least 12 characters." if request.url.path == "/api/users/signup" else
                   "Check your email and password." if request.url.path == "/api/users/login" else
                   "Check your watchlist and preferences." if request.url.path == "/api/users/workspace" else
                   "Check the report title." if request.url.path.startswith("/api/users/reports") else
                   "Check the administrator API key and API secret." if request.url.path == "/api/admin/kite-login" else
                   "Check the administrator email and password." if request.url.path.startswith("/api/admin") else
                   "Check the API key and API secret." if request.url.path == "/api/auth/start" else
                   "Check the API key, API secret, and request token." if request.url.path.startswith("/api/auth")
                   else "Check the stock symbol, period (1, 2, 3, or 5 years), and analysis settings."
                   if request.url.path.startswith(("/api/backtests", "/api/screenings")) else "Check the requested scan settings.")
        return JSONResponse({"detail": message,
                             "fields": fields}, status_code=422)

    @app.exception_handler(Exception)
    async def safe_unexpected_error(request: Request, exc: Exception):
        return JSONResponse({"detail": "The backend could not complete this request. Please try again."}, status_code=500)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/auth/status", response_model=SessionStatus)
    def status():
        return app.state.auth.status()

    @app.post("/api/auth/login", response_model=SessionStatus)
    def login(request: LoginRequest):
        return app.state.auth.login(request)

    install_admin(app, access)
    install_local_users(app, local_users, lambda: local_enabled, lambda: app.state.terminal_access.status())
    install_local_data_migration(app, local_users)
    install_user_profiles(app, profiles)

    @app.get("/api/user/availability")
    def user_availability():
        return app.state.terminal_access.status()

    @app.get("/api/user/config")
    def user_config():
        if local_enabled:
            return {"configured": True, "provider": "local", "google_enabled": False}
        return {**users.config(), "provider": "supabase"}

    from backend.terminal import install_terminal
    install_terminal(app)
    from backend.demo_portfolio import install_demo_portfolio
    install_demo_portfolio(app)
    from backend.high_probability import install_high_probability
    install_high_probability(app)
    from backend.backtests import install_backtests
    install_backtests(app)
    from backend.screenings import install_screenings
    install_screenings(app)
    install_login_flow(app, flows)

    return app


app = create_app()

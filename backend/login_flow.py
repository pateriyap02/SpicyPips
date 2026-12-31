"""Automatic Kite redirect capture; broker credentials never enter redirect URLs."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from pathlib import Path
import re
import secrets
from urllib.parse import parse_qs, urlencode

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from breakout_algo import write_json


CALLBACK_URL = "http://127.0.0.1:8000/api/auth/callback"
FRONTEND_URL = "http://127.0.0.1:5173/"
AUTHORIZE_URL = "http://127.0.0.1:8000/api/auth/authorize"
FLOW_COOKIE = "myalgo_kite_flow"
TTL_SECONDS = 600


class StartLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9]+$")
    api_secret: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("api_key", mode="before")
    @classmethod
    def trim_key(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("api_secret")
    @classmethod
    def validate_secret(cls, value):
        text = value.get_secret_value().strip()
        if not re.fullmatch(r"[A-Za-z0-9]{1,128}", text):
            raise ValueError("Enter a valid API secret.")
        return SecretStr(text)


class LoginFlows:
    def __init__(self, auth, public_url=""):
        self.auth = auth
        self.callback_url = public_url + "/api/auth/callback" if public_url else CALLBACK_URL
        self.authorize_url = public_url + "/api/auth/authorize" if public_url else AUTHORIZE_URL
        self.frontend_url = public_url + "/admin" if public_url else "http://127.0.0.1:5173/admin"
        self.secure = bool(public_url)
        self.directory = auth.store.path.parent / ".kite_login_flows"

    def now(self):
        return dt.datetime.now(dt.timezone.utc)

    def path(self, flow):
        if not isinstance(flow, str) or not re.fullmatch(r"[a-f0-9]{64}", flow):
            return None
        return self.directory / (flow + ".json")

    def read(self, flow):
        path = self.path(flow)
        if path is None:
            return None
        try:
            data = json.loads(path.read_text())
            if dt.datetime.fromisoformat(data["expires_at"]) <= self.now():
                path.unlink(missing_ok=True)
                return None
            return data
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def consume(self, flow):
        data = self.read(flow)
        if data:
            try:
                self.path(flow).unlink()  # Only the request that unlinks can exchange.
            except OSError:
                return None
        return data

    def cleanup(self):
        for path in self.directory.glob("*.json"):
            if self.read(path.stem) is None:
                path.unlink(missing_ok=True)

    async def expiry_loop(self):
        while True:
            await asyncio.to_thread(self.cleanup)
            await asyncio.sleep(30)

    def begin(self, credentials, frontend_origin=None):
        self.cleanup()
        flow = secrets.token_hex(32)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_json(self.path(flow), {"api_key": credentials.api_key,
                   "api_secret": credentials.api_secret.get_secret_value(),
                   "frontend_url": frontend_origin.rstrip('/') + '/admin' if frontend_origin else self.frontend_url,
                   "expires_at": (self.now() + dt.timedelta(seconds=TTL_SECONDS)).isoformat()}, private=True)
        return {"authorization_url": self.authorize_url + "?" + urlencode({"flow": flow}),
                "callback_url": self.callback_url, "expires_in": TTL_SECONDS}

    def redirect(self, outcome, frontend_url=None):
        response = RedirectResponse((frontend_url or self.frontend_url) + "?" + urlencode({"kite_login": outcome}), status_code=303)
        response.delete_cookie(FLOW_COOKIE, path="/api/auth", httponly=True, secure=self.secure, samesite="lax")
        return response

    def authorize(self, flow):
        pending = self.read(flow)
        if pending is None:
            return self.redirect("expired")
        sdk = self.auth.client_factory(api_key=pending["api_key"], timeout=10)
        login_url = sdk.login_url() + "&" + urlencode({"redirect_params": urlencode({"state": flow})})
        response = RedirectResponse(login_url, status_code=303)
        # The canonical loopback bridge makes this cookie work even when the
        # user originally opened the frontend through a localhost alias.
        response.set_cookie(FLOW_COOKIE, flow, max_age=TTL_SECONDS, httponly=True,
                            secure=self.secure, samesite="lax", path="/api/auth")
        return response

    def callback(self, request):
        state = request.query_params.get("state", "")
        if not state:
            nested = parse_qs(request.query_params.get("redirect_params", ""))
            state = nested.get("state", [""])[0]
        cookie = request.cookies.get(FLOW_COOKIE, "")
        if not self.path(state) or not cookie or not secrets.compare_digest(state, cookie):
            return self.redirect("invalid_state")
        pending = self.consume(state)
        if pending is None:
            return self.redirect("expired")
        frontend_url = pending.get('frontend_url', self.frontend_url)
        token = request.query_params.get("request_token", "")
        if (request.query_params.get("status", "success") != "success"
                or not re.fullmatch(r"[A-Za-z0-9]{1,128}", token)):
            return self.redirect("cancelled", frontend_url)
        from backend.main import LoginRequest
        try:
            self.auth.login(LoginRequest(api_key=pending["api_key"], api_secret=pending["api_secret"], request_token=token))
        except HTTPException as exc:
            return self.redirect("unavailable" if exc.status_code >= 500 else "rejected", frontend_url)
        except Exception:
            return self.redirect("rejected", frontend_url)
        return self.redirect("success", frontend_url)


def install_login_flow(app, flows):
    @app.post("/api/auth/start")
    def start(credentials: StartLoginRequest, request: Request):
        # The access middleware has already validated this exact frontend origin.
        return flows.begin(credentials, request.headers.get('origin'))

    @app.get("/api/auth/authorize")
    def authorize(flow: str = ""):
        return flows.authorize(flow)

    @app.get("/api/auth/callback")
    def callback(request: Request):
        return flows.callback(request)

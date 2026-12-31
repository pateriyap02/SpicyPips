"""A same-origin frontend proxy must preserve private cookies and CSRF checks."""
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
import pytest

from backend.admin_access import AdminAccess, COOKIE, Credentials
from backend.login_flow import FLOW_COOKIE
from backend.main import AuthService, SessionStore, create_app
from backend.test_support import EMAIL, PASSWORD


FRONTEND = "https://spicy-pips-example.vercel.app"
BACKEND_HOST = "spicy-pips-example.onrender.com"
PAIR = {"api_key": "testownerkey", "api_secret": "testownersecret"}


@pytest.fixture
def proxy_app(tmp_path, monkeypatch):
    monkeypatch.setenv("PUBLIC_APP_URL", FRONTEND)
    monkeypatch.setenv("FRONTEND_ORIGINS", FRONTEND)
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", BACKEND_HOST)
    monkeypatch.setenv("MYALGO_USERS_DB", str(tmp_path / "runtime/users/users.sqlite3"))
    monkeypatch.setenv("MYALGO_USER_AUTH", "local")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_PUBLISHABLE_KEY", raising=False)
    broker = Mock()
    broker.login_url.return_value = "https://kite.zerodha.com/connect/login?v=3&api_key=testownerkey"
    broker.generate_session.return_value = {"access_token": "testservertoken", "user_shortname": "Test owner"}
    broker.profile.return_value = {"user_shortname": "Test owner"}
    auth = AuthService(SessionStore(tmp_path / "runtime/kite_session.json"), Mock(return_value=broker))
    admin = AdminAccess(tmp_path / "runtime/admin/access.sqlite3", secure=True, kite_loader=lambda: None)
    admin.create_owner(Credentials(email=EMAIL, password=PASSWORD))
    app = create_app(auth, admin=admin)
    return app, auth, broker


def frontend_browser(app):
    # Browser URLs remain on the frontend; the upstream rewrite changes Host.
    return TestClient(app, base_url=FRONTEND, headers={"Origin": FRONTEND, "Host": BACKEND_HOST})


def login(browser):
    response = browser.post("/api/admin/login", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200
    return response


def test_render_host_preserves_frontend_cookie_roundtrip(proxy_app):
    app, _, _ = proxy_app
    with frontend_browser(app) as browser:
        response = login(browser)
        cookie = response.headers["set-cookie"]
        assert all(value in cookie for value in ("Secure", "HttpOnly", "SameSite=lax", "Path=/"))
        assert "domain=" not in cookie.lower()
        assert response.headers["cache-control"] == "no-store"
        saved = next(cookie for cookie in browser.cookies.jar if cookie.name == COOKIE)
        assert saved.domain == urlsplit(FRONTEND).hostname
        assert browser.get("/api/admin/session").json()["authenticated"]
        assert browser.get("/api/auth/status").status_code == 200
        assert browser.get("/api/health", headers={"Host": urlsplit(FRONTEND).hostname}).status_code == 200


def test_render_proxy_keeps_kite_flow_on_public_frontend_origin(proxy_app):
    app, auth, broker = proxy_app
    with frontend_browser(app) as browser:
        login(browser)
        response = browser.post("/api/auth/start", json=PAIR)
        assert response.status_code == 200
        start = response.json()
        assert start["callback_url"] == FRONTEND + "/api/auth/callback"
        assert start["authorization_url"].startswith(FRONTEND + "/api/auth/authorize?")
        flow = parse_qs(urlsplit(start["authorization_url"]).query)["flow"][0]
        authorization = browser.get(start["authorization_url"], follow_redirects=False)
        assert authorization.status_code == 303
        cookie = authorization.headers["set-cookie"]
        assert "Path=/api/auth" in cookie and "Secure" in cookie and "domain=" not in cookie.lower()
        assert next(cookie for cookie in browser.cookies.jar if cookie.name == FLOW_COOKIE).domain == urlsplit(FRONTEND).hostname
        callback = browser.get(start["callback_url"], params={"state": flow, "request_token": "testrequest"},
                               headers={"Origin": "https://kite.zerodha.com"}, follow_redirects=False)
        assert callback.status_code == 303
        assert callback.headers["location"] == FRONTEND + "/admin?kite_login=success"
        assert auth.store.load().access_token == "testservertoken"
        broker.generate_session.assert_called_once_with("testrequest", api_secret=PAIR["api_secret"])
        replay = browser.get(start["callback_url"], params={"state": flow, "request_token": "testrequest"}, follow_redirects=False)
        assert replay.headers["location"] == FRONTEND + "/admin?kite_login=invalid_state"
        assert broker.generate_session.call_count == 1


def test_render_host_does_not_trust_forwarded_host_or_other_services(proxy_app):
    app, _, _ = proxy_app
    with frontend_browser(app) as browser:
        for host in ("evil.example", "another-service.onrender.com"):
            response = browser.get("/api/health", headers={"Host": host, "X-Forwarded-Host": urlsplit(FRONTEND).hostname})
            assert response.status_code == 400


def test_render_hostname_is_not_allowed_without_explicit_platform_configuration(proxy_app, monkeypatch):
    app, auth, _ = proxy_app
    monkeypatch.delenv("RENDER_EXTERNAL_HOSTNAME")
    unconfigured = create_app(auth, admin=app.state.admin)
    with frontend_browser(unconfigured) as browser:
        assert browser.get("/api/health").status_code == 400
        assert browser.get("/api/health", headers={"Host": urlsplit(FRONTEND).hostname}).status_code == 200


def test_render_host_keeps_exact_browser_origin_checks(proxy_app):
    app, _, _ = proxy_app
    with frontend_browser(app) as browser:
        for origin in ("", "https://evil.example", "https://another-preview.vercel.app", "https://" + BACKEND_HOST):
            response = browser.post("/api/admin/login", headers={"Origin": origin}, json={"email": EMAIL, "password": PASSWORD})
            assert response.status_code == 403
            assert not browser.cookies.get(COOKIE)


@pytest.mark.parametrize("hostname", [
    "*", "*.onrender.com", "onrender.com", "evil.example", "service.onrender.com.evil.example",
    "https://service.onrender.com", "service.onrender.com:443", "service.onrender.com/path",
    "service.onrender.com ", "-service.onrender.com", "service-.onrender.com", "a" * 64 + ".onrender.com",
])
def test_invalid_render_hostname_fails_closed(tmp_path, monkeypatch, hostname):
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", hostname)
    monkeypatch.setenv("PUBLIC_APP_URL", FRONTEND)
    monkeypatch.setenv("MYALGO_USERS_DB", str(tmp_path / "runtime/users/users.sqlite3"))
    monkeypatch.setenv("MYALGO_USER_AUTH", "local")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_PUBLISHABLE_KEY", raising=False)
    auth = AuthService(SessionStore(tmp_path / "runtime/kite_session.json"))
    admin = AdminAccess(tmp_path / "runtime/admin/access.sqlite3", kite_loader=lambda: None)
    with pytest.raises(ValueError, match="RENDER_EXTERNAL_HOSTNAME must be an exact"):
        create_app(auth, admin=admin)

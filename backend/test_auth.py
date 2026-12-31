from backend.test_support import sign_in_owner
"""Tests use fake broker credentials and never contact Kite."""

import datetime as dt
import hashlib
import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from kiteconnect import exceptions as kite_errors

from backend.main import AuthService, IST, SavedSession, SessionStore, create_app, next_expiry


NOW = dt.datetime(2026, 11, 7, 18, 0, tzinfo=IST)
ACCESS = "serveronlyaccesstoken"
SECRET = "privateapisecret"
REQUEST = "singleuserequesttoken"
BODY = {"api_key": "publicapikey", "api_secret": SECRET, "request_token": REQUEST}


@pytest.fixture
def setup(tmp_path):
    store = SessionStore(tmp_path / "session.json", key_loader=lambda: "publicapikey")
    broker = Mock()
    broker.generate_session.return_value = {"access_token": ACCESS, "user_shortname": "Example",
                                            "public_token": "notforbrowser", "enctoken": "alsoprivate"}
    broker.profile.return_value = {"user_shortname": "Example", "user_id": "XX0000"}
    factory = Mock(return_value=broker)
    service = AuthService(store, factory, clock=lambda: NOW)
    with TestClient(create_app(service), base_url="http://127.0.0.1:8000") as client:
        sign_in_owner(client)
        yield client, service, store, broker, factory


def assert_no_secrets(response):
    assert response.headers["cache-control"] == "no-store"
    for value in (ACCESS, SECRET, REQUEST, "access_token", "enctoken", "public_token"):
        assert value not in response.text


def test_login_exchanges_through_sdk_and_only_returns_status(setup):
    client, service, store, broker, factory = setup
    response = client.post("/api/auth/login", json=BODY)
    assert response.status_code == 200
    assert response.json()["connected"] is True
    assert response.json()["display_name"] == "Example"
    factory.assert_called_once_with(api_key="publicapikey", timeout=10)
    broker.generate_session.assert_called_once_with(REQUEST, api_secret=SECRET)
    assert store.load().access_token == ACCESS
    assert_no_secrets(response)


def test_private_persistence_does_not_save_secret_or_request_token(setup):
    client, service, store, broker, factory = setup
    client.post("/api/auth/login", json=BODY)
    saved = store.path.read_text()
    assert ACCESS in saved
    assert SECRET not in saved and REQUEST not in saved
    assert store.path.stat().st_mode & 0o777 == 0o600
    assert json.loads(saved)["api_key_id"] == hashlib.sha256(b"publicapikey").hexdigest()


def test_new_app_instance_restores_disk_session_without_logging_in(setup):
    client, service, store, broker, factory = setup
    client.post("/api/auth/login", json=BODY)
    restarted = AuthService(SessionStore(store.path), factory, clock=lambda: NOW)
    with TestClient(create_app(restarted), base_url="http://localhost:8000") as second:
        sign_in_owner(second)
        response = second.get("/api/auth/status")
    assert response.json()["connected"] is True
    broker.set_access_token.assert_called_once_with(ACCESS)
    broker.profile.assert_called_once()
    assert broker.generate_session.call_count == 1
    assert_no_secrets(response)


def test_saved_session_read_from_disk_on_every_status_even_with_cache(setup):
    client, service, store, broker, factory = setup
    client.post("/api/auth/login", json=BODY)
    store.path.unlink()
    assert client.get("/api/auth/status").json()["state"] == "signed_out"


def test_existing_scanner_format_is_reused(setup):
    client, service, store, broker, factory = setup
    store.path.write_text(json.dumps({"api_key_id": hashlib.sha256(b"publicapikey").hexdigest(),
        "access_token": ACCESS, "created_at": NOW.isoformat(), "expires_at": next_expiry(NOW).isoformat()}))
    response = client.get("/api/auth/status")
    assert response.json()["connected"] is True
    broker.generate_session.assert_not_called()
    broker.set_access_token.assert_called_once_with(ACCESS)
    assert_no_secrets(response)


def test_expired_session_prompts_login_without_calling_broker(setup):
    client, service, store, broker, factory = setup
    store.save(SavedSession("publicapikey", ACCESS, NOW - dt.timedelta(days=2), NOW - dt.timedelta(days=1)))
    response = client.get("/api/auth/status")
    assert response.json()["state"] == "expired"
    assert not store.path.exists()
    factory.assert_not_called()
    assert_no_secrets(response)


def test_revoked_session_is_removed(setup):
    client, service, store, broker, factory = setup
    store.save(SavedSession("publicapikey", ACCESS, NOW, next_expiry(NOW)))
    broker.profile.side_effect = kite_errors.TokenException("private broker error " + ACCESS)
    response = client.get("/api/auth/status")
    assert response.json()["state"] == "expired"
    assert not store.path.exists()
    assert_no_secrets(response)


def test_temporary_outage_preserves_saved_session(setup):
    client, service, store, broker, factory = setup
    store.save(SavedSession("publicapikey", ACCESS, NOW, next_expiry(NOW)))
    broker.profile.side_effect = kite_errors.NetworkException("private broker error " + ACCESS)
    response = client.get("/api/auth/status")
    assert response.json()["state"] == "unavailable"
    assert response.json()["has_saved_session"] is True
    assert store.load().access_token == ACCESS
    assert_no_secrets(response)


def test_failed_new_login_does_not_replace_saved_login(setup):
    client, service, store, broker, factory = setup
    store.save(SavedSession("publicapikey", "originaltoken", NOW, next_expiry(NOW)))
    broker.generate_session.side_effect = kite_errors.TokenException(SECRET + REQUEST + ACCESS)
    response = client.post("/api/auth/login", json=BODY)
    assert response.status_code == 401
    assert store.load().access_token == "originaltoken"
    assert_no_secrets(response)


@pytest.mark.parametrize("payload", [
    {"api_key": "bad key", "api_secret": SECRET, "request_token": REQUEST},
    {**BODY, "api_secret": SECRET + "!"}, {**BODY, "request_token": REQUEST + "!"},
    {**BODY, "unknown_field": SECRET}, {"api_secret": SECRET, "request_token": REQUEST},
])
def test_validation_never_echoes_credentials(setup, payload):
    client, service, store, broker, factory = setup
    response = client.post("/api/auth/login", json=payload)
    assert response.status_code == 422
    assert_no_secrets(response)
    broker.generate_session.assert_not_called()


def test_full_redirect_url_is_supported_without_echoing_it(setup):
    client, service, store, broker, factory = setup
    url = "http://127.0.0.1/?status=success&request_token=" + REQUEST
    response = client.post("/api/auth/login", json={**BODY, "request_token": url})
    assert response.status_code == 200
    broker.generate_session.assert_called_once_with(REQUEST, api_secret=SECRET)
    assert url not in response.text
    assert_no_secrets(response)


def test_cross_site_login_is_blocked_before_sdk_call(setup):
    client, service, store, broker, factory = setup
    response = client.post("/api/auth/login", json=BODY, headers={"Origin": "https://untrusted.example"})
    assert response.status_code == 403
    factory.assert_not_called()
    assert not store.path.exists()


def test_local_frontend_origin_and_cors_preflight(setup):
    client, service, store, broker, factory = setup
    response = client.options("/api/auth/login", headers={"Origin": "http://127.0.0.1:5173",
        "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"


def test_unknown_host_is_rejected(setup):
    client, service, store, broker, factory = setup
    response = client.get("/api/auth/status", headers={"Host": "untrusted.example"})
    assert response.status_code == 400
    factory.assert_not_called()


def test_corrupt_session_fails_closed(setup):
    client, service, store, broker, factory = setup
    store.path.write_text('{"access_token": "' + ACCESS + '", "broken":')
    response = client.get("/api/auth/status")
    assert response.json()["state"] == "signed_out"
    factory.assert_not_called()
    assert_no_secrets(response)


def test_expiry_is_next_six_am_in_india():
    assert next_expiry(NOW) == dt.datetime(2026, 11, 8, 6, tzinfo=IST)
    before_six = NOW.replace(hour=5)
    assert next_expiry(before_six) == before_six.replace(hour=6)

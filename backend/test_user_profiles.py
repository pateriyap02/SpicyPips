import base64
import io
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
import pytest

from backend.admin_access import AdminAccess
from backend.main import AuthService, SessionStore, create_app
from backend.test_support import ORIGIN
from backend.user_profiles import MAX_UPLOAD, UserProfiles, install_user_profiles


USER_A = {"id": "b9d87618-ac7c-44d3-8a0d-1e6111eb1e90", "email": "a@example.com", "display_name": "A Google User", "avatar_url": "https://lh3.googleusercontent.com/a/avatar", "providers": ["google"], "email_verified": True, "role": "user"}
USER_B = {"id": "c6b1fe5d-103f-4b95-8eb0-c16f346aa8c1", "email": "b@example.com", "display_name": "B Google User", "avatar_url": "https://attacker.example/image.png", "providers": ["google"], "email_verified": True, "role": "user"}


@pytest.fixture
def profiles_client(tmp_path):
    app = FastAPI()
    app.state.users = Mock()
    profiles = UserProfiles(tmp_path / "accounts/users.sqlite3")
    install_user_profiles(app, profiles)

    def identity(request):
        token = request.headers.get("authorization")
        if token == "Bearer user-a": return USER_A
        if token == "Bearer user-b": return USER_B
        return None

    app.state.users.identity.side_effect = identity
    with TestClient(app, base_url="http://127.0.0.1:8000", headers={"Origin": ORIGIN}) as client:
        yield client, profiles


def photo_bytes(fmt="PNG", color=(200, 70, 230, 255)):
    image = Image.new("RGBA", (32, 24), color)
    output = io.BytesIO()
    image.save(output, format=fmt)
    return output.getvalue()


def test_google_profile_is_verified_and_isolated_by_server_identity(profiles_client):
    client, _ = profiles_client
    assert client.get("/api/user/profile").status_code == 401
    saved = client.patch("/api/user/profile", headers={"Authorization": "Bearer user-a"}, json={"display_name": "  A Sample  "})
    assert saved.status_code == 200
    assert saved.json()["display_name"] == "A Sample"
    assert saved.json()["email"] == USER_A["email"]
    assert saved.json()["provider"] == "Google"
    assert saved.json()["google_avatar_url"] == USER_A["avatar_url"]

    other = client.get("/api/user/profile", headers={"Authorization": "Bearer user-b"}).json()
    assert other["display_name"] == USER_B["display_name"]
    assert other["email"] == USER_B["email"]
    assert other["google_avatar_url"] is None
    assert client.patch("/api/user/profile", headers={"Authorization": "Bearer user-a"}, json={"display_name": "Takeover", "user_id": USER_B["id"]}).status_code == 422


def test_avatar_is_decoded_reencoded_and_never_crosses_accounts(profiles_client):
    client, profiles = profiles_client
    response = client.put("/api/user/profile/avatar", headers={"Authorization": "Bearer user-a", "Content-Type": "image/png"}, content=photo_bytes())
    assert response.status_code == 200
    body = response.json()
    assert body["avatar_data"].startswith("data:image/webp;base64,")
    encoded = body["avatar_data"].split(",", 1)[1]
    stored = base64.b64decode(encoded)
    assert Image.open(io.BytesIO(stored)).format == "WEBP"
    assert profiles.get(USER_B)["avatar_data"] is None

    removed = client.delete("/api/user/profile/avatar", headers={"Authorization": "Bearer user-b"})
    assert removed.status_code == 200
    assert client.get("/api/user/profile", headers={"Authorization": "Bearer user-a"}).json()["avatar_data"]


@pytest.mark.parametrize(("content_type", "content", "status"), [
    ("image/svg+xml", b"<svg xmlns='http://www.w3.org/2000/svg'/>", 415),
    ("image/png", b"not a png", 400),
    ("image/jpeg", photo_bytes("PNG"), 400),
    ("image/png", b"x" * (MAX_UPLOAD + 1), 413),
])
def test_avatar_upload_validation_rejects_unsafe_or_malformed_input(profiles_client, content_type, content, status):
    client, _ = profiles_client
    response = client.put("/api/user/profile/avatar", headers={"Authorization": "Bearer user-a", "Content-Type": content_type}, content=content)
    assert response.status_code == status


def test_profile_requires_verified_google_identity(profiles_client):
    client, _ = profiles_client
    invalid = {**USER_A, "providers": ["email"], "email_verified": False}
    client.app.state.users.identity.side_effect = lambda request: invalid if request.headers.get("authorization") == "Bearer user-a" else USER_B
    response = client.get("/api/user/profile", headers={"Authorization": "Bearer user-a"})
    assert response.status_code == 403


def test_profile_remains_available_when_market_is_closed_but_terminal_stays_gated(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_example")
    monkeypatch.setenv("MYALGO_USER_AUTH", "supabase")
    admin = AdminAccess(tmp_path / "admin/access.sqlite3", allow_setup=False, kite_loader=lambda: None)
    app = create_app(AuthService(SessionStore(tmp_path / "market.json")), admin=admin)
    app.state.terminal_access.status = Mock(return_value={"available": False, "code": "market_closed", "message": "Closed"})
    provider_user = Mock(status_code=200)
    provider_user.json.return_value = {"id": USER_A["id"], "email": USER_A["email"], "email_confirmed_at": "2026-11-12T00:00:00Z", "app_metadata": {"provider": "google"}, "user_metadata": {"full_name": "A Google User"}}
    provider_get = Mock(return_value=provider_user)
    with TestClient(app, base_url="http://127.0.0.1:8000", headers={"Origin": ORIGIN}) as client, patch("backend.user_access.requests.get", provider_get):
        headers = {"Authorization": "Bearer verified-user-token"}
        assert client.get("/api/user/profile", headers=headers).status_code == 200
        market = client.get("/api/terminal", headers=headers)
        assert market.status_code == 503 and market.json()["code"] == "market_closed"
        assert provider_get.call_count == 1

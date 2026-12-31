"""Check the public hosting boundary using isolated files and databases."""

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    monkeypatch.setenv("PUBLIC_APP_URL", "https://spicypips.com")
    monkeypatch.setenv("KITE_SESSION_PATH", str(tmp_path / "private/session.json"))
    monkeypatch.setenv("MYALGO_ADMIN_DB", str(tmp_path / "private/admin.sqlite3"))
    monkeypatch.setenv("MYALGO_USERS_DB", str(tmp_path / "private/users.sqlite3"))
    monkeypatch.setenv("MYALGO_USER_AUTH", "local")
    monkeypatch.setenv("MYALGO_ALLOW_LOCAL_SETUP", "1")
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>Spicy Pips</html>")
    (dist / "assets/app.js").write_text("console.log('ready')")
    (tmp_path / "private.txt").write_text("must stay private")
    (dist / "escape.txt").symlink_to(tmp_path / "private.txt")
    from deploy.mac_app import create_hosted_app
    with TestClient(create_hosted_app(dist), base_url="https://spicypips.com") as client:
        yield client


def test_pages_and_assets(hosted):
    for path in ("/", "/admin", "/terminal", "/about"):
        response = hosted.get(path)
        assert response.status_code == 200
        assert "Spicy Pips" in response.text
        assert response.headers["x-content-type-options"] == "nosniff"
    assert hosted.get("/assets/app.js").status_code == 200
    assert hosted.get("/api/health").json() == {"status": "ok"}


def test_private_files_and_missing_assets_never_become_pages(hosted):
    for path in ("/credentials.rtf", "/kite_session.json", "/.env",
                 "/.myalgo_admin/access.sqlite3", "/escape.txt", "/assets/missing.js",
                 "/%2e%2e/private.txt", "/unknown-page"):
        response = hosted.get(path)
        assert response.status_code == 404
        assert "must stay private" not in response.text
        assert "<html>" not in response.text


def test_api_and_host_protection_remain_active(hosted):
    assert hosted.get("/api/terminal").status_code == 401
    assert hosted.get("/api/admin/session").json()["setup_available"] is False
    assert hosted.get("/", headers={"Host": "evil.example"}).status_code == 400
    assert hosted.post("/api/admin/login", json={}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_www_redirects_to_canonical_domain(hosted):
    response = hosted.get("https://www.spicypips.com/about?source=test", follow_redirects=False)
    assert response.status_code == 308
    assert response.headers["location"] == "https://spicypips.com/about?source=test"


def test_hashed_assets_are_immutable_but_pages_and_private_endpoints_are_not(hosted, tmp_path):
    (tmp_path / 'dist/assets/app-testhash.js').write_text("console.log('asset')")
    asset = hosted.get('/assets/app-testhash.js')
    assert asset.status_code == 200
    assert asset.headers['cache-control'] == 'public, max-age=31536000, immutable'
    assert 'pragma' not in asset.headers
    response = hosted.get('/terminal')
    assert response.headers['cache-control'] == 'no-store'
    assert "script-src 'self'" in response.headers['content-security-policy']

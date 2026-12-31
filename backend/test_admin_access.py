from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit
import hashlib

from fastapi.testclient import TestClient
import pytest

from backend.admin_access import AdminAccess, COOKIE, Credentials, SESSION_SECONDS
from backend.main import AuthService, SessionStore, create_app
from backend.test_support import EMAIL, PASSWORD, ORIGIN


@pytest.fixture
def admin_app(tmp_path):
    clock = Mock(return_value=1000.0)
    admin = AdminAccess(tmp_path / 'private/access.sqlite3', allow_setup=True, secure=False, clock=clock)
    broker = Mock()
    auth = AuthService(SessionStore(tmp_path / 'session.json'), broker)
    app = create_app(auth, admin=admin)
    with TestClient(app, base_url='http://127.0.0.1:8000', client=('127.0.0.1', 1234), headers={'Origin': ORIGIN}) as client:
        yield client, app, admin, clock, broker


def setup_owner(client):
    response = client.post('/api/admin/setup', json={'email': EMAIL, 'password': PASSWORD})
    assert response.status_code == 200
    return response


@pytest.mark.parametrize('method,path', [
    ('GET', '/api/auth/status'), ('POST', '/api/auth/login'), ('POST', '/api/auth/start'),
    ('GET', '/api/terminal'),
    ('POST', '/api/terminal/refresh'), ('GET', '/api/terminal/export'), ('GET', '/api/terminal/job'),
    ('GET', '/api/backtests'), ('GET', '/api/backtests/options'), ('POST', '/api/backtests'),
    ('GET', '/api/screenings'), ('GET', '/api/screenings/options'), ('POST', '/api/screenings'),
    ('GET', '/api/backtests/' + 'a'*32 + '/export'), ('GET', '/api/terminal/stocks/AAA'),
])
def test_anonymous_api_access_is_denied_before_broker_or_files(admin_app, method, path):
    client, app, admin, clock, broker = admin_app
    response = client.request(method, path)
    assert response.status_code == 401
    assert response.headers['cache-control'] == 'no-store'
    broker.assert_not_called()


def test_setup_creates_only_one_owner_and_secure_opaque_session(admin_app):
    client, app, admin, clock, broker = admin_app
    assert client.get('/api/admin/session').json()['setup_available']
    response = setup_owner(client)
    assert 'HttpOnly' in response.headers['set-cookie']
    assert 'SameSite=lax' in response.headers['set-cookie']
    assert 'Path=/' in response.headers['set-cookie']
    token = client.cookies.get(COOKIE)
    with admin.database() as db:
        digest, = db.execute('SELECT digest FROM sessions').fetchone()
        stored, = db.execute('SELECT password_hash FROM owner').fetchone()
    assert digest == hashlib.sha256(token.encode()).hexdigest()
    assert PASSWORD not in stored and PASSWORD not in response.text
    assert admin.path.stat().st_mode & 0o777 == 0o600
    assert admin.path.parent.stat().st_mode & 0o777 == 0o700
    assert client.get('/api/auth/status').status_code == 200
    assert client.post('/api/admin/setup', json={'email': 'other@example.com', 'password': PASSWORD}).status_code == 409
    assert client.get('/api/admin/session').json()['identity']['email'] == EMAIL


def test_remote_and_production_setup_are_disabled(admin_app):
    client, app, admin, *_ = admin_app
    with TestClient(app, base_url='http://127.0.0.1:8000', client=('203.0.113.4', 111), headers={'Origin': ORIGIN}) as remote:
        assert not remote.get('/api/admin/session').json()['setup_available']
        assert remote.post('/api/admin/setup', json={'email': EMAIL, 'password': PASSWORD}).status_code == 403
    admin.allow_setup = False
    assert client.post('/api/admin/setup', json={'email': EMAIL, 'password': PASSWORD}).status_code == 403


def test_owner_setup_password_strength_and_safe_validation(admin_app):
    client, *_ = admin_app
    response = client.post('/api/admin/setup', json={'email': EMAIL, 'password': 'short'})
    assert response.status_code == 422
    response = client.post('/api/admin/setup', json={'email': 'invalid', 'password': PASSWORD})
    assert response.status_code == 422 and PASSWORD not in response.text


def test_logout_revokes_cookie_even_if_replayed(admin_app):
    client, app, admin, *_ = admin_app
    setup_owner(client)
    token = client.cookies.get(COOKIE)
    assert client.post('/api/admin/logout').status_code == 200
    client.cookies.set(COOKIE, token)
    assert client.get('/api/auth/status').status_code == 401
    assert not client.get('/api/admin/session').json()['authenticated']


def test_persistence_expiry_and_tampering(admin_app):
    client, app, admin, clock, _ = admin_app
    setup_owner(client)
    token = client.cookies.get(COOKIE)
    restarted = AdminAccess(admin.path, secure=False, clock=clock)
    assert restarted.identity(Mock(cookies={COOKIE: token}))['email'] == EMAIL
    assert restarted.identity(Mock(cookies={COOKIE: token+'x'})) is None
    clock.return_value += SESSION_SECONDS + 1
    assert client.get('/api/auth/status').status_code == 401


def test_wrong_password_throttle_survives_new_app_service(admin_app):
    client, app, admin, clock, _ = admin_app
    setup_owner(client)
    for _ in range(5):
        response = client.post('/api/admin/login', json={'email': EMAIL, 'password': 'wrong'})
        assert response.status_code == 401
    app.state.admin = AdminAccess(admin.path, secure=False, clock=clock)
    assert client.post('/api/admin/login', json={'email': EMAIL, 'password': PASSWORD}).status_code == 429
    clock.return_value += 301
    assert client.post('/api/admin/login', json={'email': EMAIL, 'password': PASSWORD}).status_code == 200


def test_cross_site_and_missing_origin_writes_are_rejected(admin_app):
    client, *_ = admin_app
    for origin in ('https://evil.example', ''):
        response = client.post('/api/admin/setup', headers={'Origin': origin}, json={'email': EMAIL, 'password': PASSWORD})
        assert response.status_code == 403


def test_production_urls_secure_cookies_and_hosts(admin_app, monkeypatch):
    client, app, admin, clock, broker = admin_app
    monkeypatch.setenv('PUBLIC_APP_URL', 'https://myalgo.example')
    hosted = create_app(app.state.auth)
    access = hosted.state.admin
    access.create_owner(Credentials(email=EMAIL, password=PASSWORD))
    broker.return_value.login_url.return_value = 'https://kite.zerodha.com/connect/login?v=3'
    with TestClient(hosted, base_url='https://myalgo.example', headers={'Origin': 'https://myalgo.example'}) as browser:
        response = browser.post('/api/admin/login', json={'email': EMAIL, 'password': PASSWORD})
        assert response.status_code == 200 and 'Secure' in response.headers['set-cookie']
        start = browser.post('/api/auth/start', json={'api_key': 'key', 'api_secret': 'secret'}).json()
        assert start['callback_url'] == 'https://myalgo.example/api/auth/callback'
        assert start['authorization_url'].startswith('https://myalgo.example/api/auth/authorize?')
        redirect = browser.get(start['authorization_url'], follow_redirects=False)
        assert 'Secure' in redirect.headers['set-cookie']
        flow = parse_qs(urlsplit(start['authorization_url']).query)['flow'][0]
        cancelled = browser.get('/api/auth/callback', params={'state': flow, 'status': 'error'}, follow_redirects=False)
        assert cancelled.headers['location'] == 'https://myalgo.example/admin?kite_login=cancelled'
        assert browser.get('/api/health', headers={'Host': 'evil.example'}).status_code == 400


def test_customer_cannot_promote_itself_or_read_admin_reports(admin_app):
    client, app, admin, *_ = admin_app
    app.state.users.identity = Mock(return_value={'id': 'user-a', 'role': 'admin'})
    app.state.terminal_access.status = Mock(return_value={'available': True, 'message': 'Ready'})
    for path in ('/api/terminal', '/api/auth/status', '/api/backtests', '/api/screenings', '/api/terminal/job'):
        assert client.get(path).status_code == 401
    with patch.object(app.state.terminal, 'start', return_value={'id': 'shared-scan', 'state': 'running'}):
        assert client.post('/api/terminal/refresh').status_code == 401

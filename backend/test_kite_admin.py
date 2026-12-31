"""Only the configured owner pair may create a Kite administrator session."""
import datetime as dt
import hashlib
import json
import sqlite3
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
import pytest

from backend.admin_access import AdminAccess, COOKIE, Credentials
from backend.main import AuthService, SessionStore, SavedSession, IST, create_app, administrator_kite_credentials
from backend.test_support import ORIGIN, EMAIL, PASSWORD

PAIR = {'api_key': 'ownerkey', 'api_secret': 'ownersecret'}


@pytest.fixture
def portal(tmp_path):
    access = AdminAccess(tmp_path / 'admin/access.sqlite3', secure=False, kite_loader=lambda: dict(PAIR))
    broker = Mock()
    broker.login_url.return_value = 'https://kite.zerodha.com/connect/login?v=3&api_key=ownerkey'
    broker.generate_session.return_value = {'access_token': 'serveronlytoken', 'user_shortname': 'Owner'}
    broker.profile.return_value = {'user_shortname': 'Owner'}
    auth = AuthService(SessionStore(tmp_path / 'kite_session.json'), Mock(return_value=broker))
    app = create_app(auth, admin=access)
    with TestClient(app, base_url='http://127.0.0.1:8000', headers={'Origin': ORIGIN}) as client:
        yield client, access, auth, broker


def test_owner_pair_signs_in_without_email_registration_and_finishes_kite_redirect(portal):
    client, access, auth, broker = portal
    options = client.get('/api/admin/session').json()
    assert options['kite_login_available'] and not options['configured']
    response = client.post('/api/admin/kite-login', json=PAIR)
    assert response.status_code == 200 and response.json()['authenticated']
    assert 'HttpOnly' in response.headers['set-cookie']
    assert client.get('/api/admin/session').json()['authenticated']
    assert not access.configured()  # No invented email/password account.
    flow = parse_qs(urlsplit(response.json()['authorization_url']).query)['flow'][0]
    redirected = client.get('/api/auth/authorize', params={'flow': flow}, follow_redirects=False)
    assert redirected.status_code == 303
    completed = client.get('/api/auth/callback', params={'state': flow, 'request_token': 'freshrequest'}, follow_redirects=False)
    assert completed.headers['location'].endswith('/admin?kite_login=success')
    assert client.get('/api/auth/status').json()['connected']
    assert 'ownersecret' not in response.text and 'ownerkey' not in response.text
    with access.database() as db:
        digest, principal = db.execute('SELECT digest, principal FROM sessions').fetchone()
    assert principal.startswith('kite:') and 'ownersecret' not in principal
    assert digest == hashlib.sha256(client.cookies.get(COOKIE).encode()).hexdigest()


@pytest.mark.parametrize('body', [dict(PAIR, api_key='anothertraderskey'), dict(PAIR, api_secret='wrongsecret')])
def test_other_kite_apps_and_wrong_secrets_never_grant_admin(portal, body):
    client, access, auth, broker = portal
    response = client.post('/api/admin/kite-login', json=body)
    assert response.status_code == 401
    assert not client.cookies.get(COOKIE)
    assert client.get('/api/auth/status').status_code == 401
    assert not list(client.app.state.login_flows.directory.glob('*.json'))
    broker.generate_session.assert_not_called()


def test_verified_saved_connection_is_reused_without_a_new_kite_login(portal):
    client, access, auth, broker = portal
    now = dt.datetime.now(IST)
    auth.store.save(SavedSession('ownerkey', 'existingtoken', now, now + dt.timedelta(hours=1), 'Owner'))
    response = client.post('/api/admin/kite-login', json=PAIR)
    assert response.status_code == 200 and 'authorization_url' not in response.json()
    broker.profile.assert_called_once()
    broker.generate_session.assert_not_called()
    assert auth.store.load().access_token == 'existingtoken'


def test_different_saved_app_is_not_reused_or_replaced_before_callback(portal):
    client, access, auth, broker = portal
    now = dt.datetime.now(IST)
    auth.store.save(SavedSession('differentkey', 'existingtoken', now, now + dt.timedelta(hours=1), 'Other connection'))
    response = client.post('/api/admin/kite-login', json=PAIR)
    assert 'authorization_url' in response.json()
    assert auth.store.load().api_key == 'differentkey'
    broker.profile.assert_not_called()


def test_rotation_and_logout_invalidate_kite_admin_cookies(portal):
    client, access, auth, broker = portal
    client.post('/api/admin/kite-login', json=PAIR)
    token = client.cookies.get(COOKIE)
    access.kite_loader = lambda: {**PAIR, 'api_secret': 'rotatedsecret'}
    assert client.get('/api/auth/status').status_code == 401
    access.kite_loader = lambda: dict(PAIR)
    assert client.get('/api/auth/status').status_code == 200
    assert client.post('/api/admin/logout').status_code == 200
    client.cookies.set(COOKIE, token)
    assert client.get('/api/auth/status').status_code == 401


def test_unconfigured_and_cross_site_login_fail_closed(portal):
    client, access, auth, broker = portal
    for origin in ('https://evil.example', ''):
        assert client.post('/api/admin/kite-login', json=PAIR, headers={'Origin': origin}).status_code == 403
    access.kite_loader = lambda: None
    response = client.post('/api/admin/kite-login', json=PAIR)
    assert response.status_code == 503
    assert 'ownersecret' not in response.text and not client.cookies.get(COOKIE)


def test_rate_limit_covers_api_secret_guesses_and_password_guesses_together(portal):
    client, access, auth, broker = portal
    for _ in range(4):
        assert client.post('/api/admin/kite-login', json={**PAIR, 'api_secret': 'wrong'}).status_code == 401
    assert client.post('/api/admin/login', json={'email': EMAIL, 'password': PASSWORD}).status_code == 401
    assert client.post('/api/admin/kite-login', json=PAIR).status_code == 429


def test_migration_preserves_existing_password_session(tmp_path):
    path = tmp_path / 'private/access.sqlite3'
    path.parent.mkdir()
    token = 'preexisting-session'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE sessions (digest TEXT PRIMARY KEY, expires REAL NOT NULL)')
        db.execute('INSERT INTO sessions VALUES (?, ?)', (hashlib.sha256(token.encode()).hexdigest(), 99999999999))
    access = AdminAccess(path, secure=False)
    access.create_owner(Credentials(email=EMAIL, password=PASSWORD))
    assert access.identity(Mock(cookies={COOKIE: token}))['email'] == EMAIL


def test_production_does_not_implicitly_accept_local_scanner_credentials(monkeypatch):
    monkeypatch.setenv('PUBLIC_APP_URL', 'https://myalgo.example')
    for key in ('MYALGO_ADMIN_KITE_API_KEY', 'MYALGO_ADMIN_KITE_API_SECRET', 'MYALGO_ADMIN_KITE_CREDENTIALS_PATH'):
        monkeypatch.delenv(key, raising=False)
    assert administrator_kite_credentials() is None
    monkeypatch.setenv('MYALGO_ADMIN_KITE_API_KEY', PAIR['api_key'])
    monkeypatch.setenv('MYALGO_ADMIN_KITE_API_SECRET', PAIR['api_secret'])
    assert administrator_kite_credentials() == PAIR

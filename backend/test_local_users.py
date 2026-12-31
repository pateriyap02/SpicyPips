import datetime as dt
import hashlib
import json
import os
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
import pytest

from backend.main import create_app
from backend.local_users import COOKIE, SESSION_SECONDS, LocalUsers
from backend.test_support import ORIGIN, sign_in_owner

PASSWORD = 'test-only-user-password-456'
A = {'email': 'a@example.com', 'display_name': 'Alice', 'password': PASSWORD}
B = {'email': 'b@example.com', 'display_name': 'Bob', 'password': PASSWORD}
MARKET = {'summary': {'universe_count': 500}, 'signals': [{'symbol': 'AAA', 'entry': 100}], 'stocks': []}


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    monkeypatch.setenv('MYALGO_USER_AUTH', 'local')
    monkeypatch.setenv('MYALGO_ADMIN_KITE_API_KEY', 'testownerkey')
    monkeypatch.setenv('MYALGO_ADMIN_KITE_API_SECRET', 'testownersecret')
    auth = SimpleNamespace(store=SimpleNamespace(path=tmp_path / 'broker.json'), status=Mock())
    app = create_app(auth)
    app.state.terminal_access.status = Mock(return_value={"available": True, "message": "Ready"})
    app.state.terminal.snapshot = Mock(return_value=MARKET)
    app.state.terminal.market_ticker = Mock(return_value={"state": "live", "indices": [], "gainers": [], "losers": []})
    app.state.terminal.root = tmp_path
    app.state.terminal.jobs = tmp_path / 'data_cache/terminal/jobs'
    app.state.backtests.root = tmp_path
    app.state.backtests.jobs = tmp_path / 'data_cache/backtests/jobs'
    clock = Mock(return_value=time.time())
    app.state.local_users.clock = clock
    with TestClient(app, base_url='http://127.0.0.1:8000', headers={'Origin': ORIGIN}) as client:
        yield client, app, auth, clock


def register(client, body=A):
    result = client.post('/api/users/signup', json=body)
    assert result.status_code == 201, result.text
    return result


def second_client(app):
    return TestClient(app, base_url='http://127.0.0.1:8000', headers={'Origin': ORIGIN})


def test_signup_creates_private_identity_without_admin_or_broker_access(accounts):
    client, app, auth, clock = accounts
    assert client.get('/api/user/config').json() == {'configured': True, 'provider': 'local', 'google_enabled': False}
    response = register(client)
    user = response.json()['user']
    assert user['email'] == A['email'] and user['display_name'] == 'Alice' and user['role'] == 'user'
    assert PASSWORD not in response.text and 'password_hash' not in response.text
    cookie = response.headers['set-cookie']
    assert 'HttpOnly' in cookie and 'SameSite=lax' in cookie
    assert client.get('/api/users/session').json()['user'] == user
    assert client.get('/api/users/workspace').json() == {'watchlist': [], 'preferences': {'sort': 'recent'}}
    assert client.get('/api/terminal').json() == MARKET
    for path in ('/api/auth/status', '/api/screenings', '/api/admin/not-a-route'):
        assert client.get(path).status_code == 401
    for path in ('/api/terminal/job', '/api/terminal/market-ticker', '/api/backtests', '/api/backtests/options'):
        assert client.get(path).status_code == 200
    for path in ('/api/auth/start', '/api/auth/login', '/api/screenings'):
        assert client.post(path, json={}).status_code == 401
    with patch.object(app.state.terminal, 'start', return_value={'id': 'shared-scan', 'state': 'running'}) as start:
        response = client.post('/api/terminal/refresh')
        assert response.status_code == 202 and response.json()['job']['id'] == 'shared-scan'
        start.assert_called_once()
    auth.status.assert_not_called()


def test_customer_scanner_is_shared_and_historical_jobs_are_private_and_serialized(accounts, tmp_path):
    alice, app, *_ = accounts
    alice_user = register(alice).json()['user']
    bob = second_client(app)
    bob_user = register(bob, B).json()['user']
    owner = second_client(app)
    sign_in_owner(owner)

    app.state.backtests.available_stocks = Mock(return_value=[{
        'symbol': 'AAA', 'company_name': 'Alpha', 'instrument_token': 123,
    }])
    payload = {'symbol': 'AAA', 'years': 1}
    with patch('backend.backtests.subprocess.Popen', return_value=SimpleNamespace(pid=os.getpid())) as spawn:
        started = alice.post('/api/backtests', json=payload)
        assert started.status_code == 202
        identifier = started.json()['job']['id']
        assert alice.get('/api/backtests').json()['jobs'][0]['id'] == identifier
        assert alice.get(f'/api/backtests/{identifier}') .status_code == 200
        assert bob.get('/api/backtests').json() == {'jobs': []}
        assert bob.get(f'/api/backtests/{identifier}').status_code == 404
        assert bob.get(f'/api/backtests/{identifier}/result').status_code == 404
        assert bob.get(f'/api/backtests/{identifier}/trades.csv').status_code == 404
        assert owner.get(f'/api/backtests/{identifier}').status_code == 404
        assert bob.post('/api/backtests', json=payload).status_code == 409
        assert spawn.call_count == 1
    google_id = 'google-account-123'
    assert app.state.backtests.transfer_user_jobs(alice_user['id'], google_id) == 1
    assert app.state.backtests.status(identifier, google_id)['id'] == identifier
    assert app.state.backtests.folder(identifier, google_id).is_dir()
    with pytest.raises(Exception) as missing:
        app.state.backtests.folder(identifier, bob_user['id'])
    assert getattr(missing.value, 'status_code', None) == 404
    assert app.state.backtests.folder(identifier, alice_user['id']).is_dir()
    assert bob_user['id'] != alice_user['id']
    assert alice.get('/api/screenings').status_code == 401
    assert bob.post('/api/admin/kite-login', json={'api_key': 'a', 'api_secret': 'b'}).status_code == 401


def test_user_sign_in_survives_when_market_feed_is_closed(accounts):
    client, app, *_ = accounts
    app.state.terminal_access.status.return_value = {'available': False, 'message': 'Market is closed'}
    user = register(client).json()['user']
    assert client.get('/api/users/session').json()['user'] == user
    assert client.get('/api/users/workspace').status_code == 200
    market = client.get('/api/terminal')
    ticker = client.get('/api/terminal/market-ticker')
    assert market.status_code == ticker.status_code == 503
    assert market.json()['code'] == ticker.json()['code'] == 'market_closed'


def test_password_hashing_private_disk_and_opaque_cookie(accounts):
    client, app, *_ = accounts
    response = register(client)
    access = app.state.local_users
    with access.database() as db:
        user = db.execute('SELECT * FROM users').fetchone()
        session = db.execute('SELECT * FROM sessions').fetchone()
    assert user['password_hash'] != PASSWORD and PASSWORD not in access.path.read_bytes().decode('latin1')
    assert session['digest'] == hashlib.sha256(client.cookies.get(COOKIE).encode()).hexdigest()
    assert client.cookies.get(COOKIE) not in response.text
    assert access.path.stat().st_mode & 0o777 == 0o600
    assert access.path.parent.stat().st_mode & 0o777 == 0o700


def test_login_restores_case_normalized_email_and_returns_generic_rejection(accounts):
    client, *_ = accounts
    register(client)
    client.post('/api/users/logout')
    missing = client.post('/api/users/login', json={'email': 'unknown@example.com', 'password': PASSWORD})
    wrong = client.post('/api/users/login', json={'email': A['email'], 'password': 'wrong'})
    assert missing.status_code == wrong.status_code == 401
    assert missing.json() == wrong.json()
    valid = client.post('/api/users/login', json={'email': ' A@EXAMPLE.COM ', 'password': PASSWORD})
    assert valid.status_code == 200 and valid.json()['user']['email'] == A['email']


def test_duplicate_account_does_not_overwrite_existing_data(accounts):
    client, app, *_ = accounts
    user = register(client).json()['user']
    assert client.post('/api/users/workspace', json={'watchlist': ['AAA'], 'preferences': {'sort': 'az'}}).status_code == 200
    response = client.post('/api/users/signup', json={**A, 'email': 'A@EXAMPLE.COM', 'display_name': 'Attacker'})
    assert response.status_code == 409
    assert client.get('/api/users/session').json()['user'] == user
    assert client.get('/api/users/workspace').json()['watchlist'] == ['AAA']


@pytest.mark.parametrize('extra', [{'role': 'admin'}, {'user_id': 'someone-else'}, {'api_secret': 'private'}])
def test_signup_cannot_accept_admin_roles_or_caller_supplied_identity(accounts, extra):
    client, *_ = accounts
    response = client.post('/api/users/signup', json={**A, **extra})
    assert response.status_code == 422 and PASSWORD not in response.text
    assert not client.get('/api/users/session').json()['authenticated']


def test_validation_strength_and_safe_errors(accounts):
    client, *_ = accounts
    for body in ({**A, 'password': 'short'}, {**A, 'email': 'invalid'}, {**A, 'display_name': '   '}):
        response = client.post('/api/users/signup', json=body)
        assert response.status_code == 422 and PASSWORD not in response.text
    register(client)
    for body in ({'watchlist': ['../../credentials']}, {'watchlist': [], 'preferences': {'role': 'admin'}}, {'watchlist': [], 'user_id': 'someone-else'}):
        assert client.post('/api/users/workspace', json=body).status_code == 422


def test_two_users_cannot_read_change_or_delete_each_others_data(accounts):
    client, app, *_ = accounts
    first = register(client).json()['user']
    assert client.post('/api/users/workspace', json={'watchlist': ['AAA'], 'preferences': {'sort': 'az'}}).status_code == 200
    report_a = client.post('/api/users/reports', json={'title': 'Alice research'}).json()['id']
    with second_client(app) as bob:
        second = register(bob, B).json()['user']
        assert first['id'] != second['id']
        assert bob.get('/api/users/workspace').json()['watchlist'] == []
        assert bob.post('/api/users/workspace', json={'watchlist': ['BBB'], 'preferences': {'sort': 'volume'}}).status_code == 200
        assert bob.get('/api/users/reports').json() == {'reports': []}
        assert bob.get('/api/users/reports/' + report_a).status_code == 404
        assert bob.post('/api/users/reports/' + report_a + '/delete').status_code == 404
        assert bob.post('/api/users/workspace', json={'watchlist': ['STOLEN'], 'user_id': first['id']}).status_code == 422
        assert bob.post('/api/users/reports', json={'title': 'Spoofed', 'user_id': first['id']}).status_code == 422
        report_b = bob.post('/api/users/reports', json={'title': 'Bob research'}).json()['id']
        assert client.get('/api/users/reports/' + report_b).status_code == 404
        assert bob.get('/api/users/reports/' + report_b).json()['snapshot']['watchlist'] == ['BBB']
        assert bob.post('/api/users/reports/' + report_b + '/delete').status_code == 200
        assert bob.get('/api/users/reports').json() == {'reports': []}
    assert client.get('/api/users/workspace').json()['watchlist'] == ['AAA']
    report = client.get('/api/users/reports/' + report_a).json()
    assert report['snapshot']['watchlist'] == ['AAA'] and report['title'] == 'Alice research'
    assert len(client.get('/api/users/reports').json()['reports']) == 1


def test_stale_tab_cannot_write_old_account_data_into_new_account(accounts):
    client, app, *_ = accounts
    first = register(client).json()['user']
    client.post('/api/users/logout')
    second = register(client, B).json()['user']
    response = client.post('/api/users/workspace', headers={'X-MyAlgo-User': first['id']}, json={'watchlist': ['AAA']})
    assert response.status_code == 403
    assert client.get('/api/users/workspace', headers={'X-MyAlgo-User': second['id']}).json()['watchlist'] == []


def test_logout_revokes_replayed_cookie_and_keeps_admin_login_independent(accounts):
    client, app, *_ = accounts
    sign_in_owner(client)
    register(client)
    token = client.cookies.get(COOKIE)
    assert client.post('/api/users/logout').status_code == 200
    client.cookies.set(COOKIE, token)
    assert not client.get('/api/users/session').json()['authenticated']
    assert client.get('/api/users/workspace').status_code == 401
    assert client.get('/api/admin/session').json()['authenticated']
    assert client.get('/api/users/reports').status_code == 401


def test_sessions_survive_restart_expire_and_reject_tampering(accounts):
    client, app, auth, clock = accounts
    register(client)
    token = client.cookies.get(COOKIE)
    restarted = create_app(auth)
    restarted.state.terminal_access.status = Mock(return_value={"available": True, "message": "Ready"})
    restarted.state.local_users.clock = clock
    with second_client(restarted) as browser:
        browser.cookies.set(COOKIE, token)
        assert browser.get('/api/users/session').json()['authenticated']
        browser.cookies.set(COOKIE, token + 'tampered')
        assert not browser.get('/api/users/session').json()['authenticated']
        browser.cookies.set(COOKIE, token)
        clock.return_value += SESSION_SECONDS + 1
        assert browser.get('/api/users/workspace').status_code == 401


def test_signup_and_login_rate_limits_are_persistent(accounts):
    client, app, _, clock = accounts
    register(client)
    for _ in range(10):
        assert client.post('/api/users/login', json={'email': A['email'], 'password': 'wrong'}).status_code == 401
    assert client.post('/api/users/login', json={'email': A['email'], 'password': PASSWORD}).status_code == 429
    clock.return_value += 301
    assert client.post('/api/users/login', json={'email': A['email'], 'password': PASSWORD}).status_code == 200


@pytest.mark.parametrize('path', ['/api/users/signup', '/api/users/login', '/api/users/logout', '/api/users/workspace'])
def test_cross_site_and_missing_origin_writes_are_rejected(accounts, path):
    client, *_ = accounts
    for origin in ('https://evil.example', ''):
        assert client.post(path, json=A, headers={'Origin': origin}).status_code == 403


def test_existing_local_accounts_do_not_disappear_when_provider_keys_are_added(accounts, monkeypatch):
    client, app, auth, _ = accounts
    register(client)
    monkeypatch.setenv('MYALGO_USER_AUTH', 'auto')
    monkeypatch.setenv('SUPABASE_URL', 'https://example.supabase.co')
    monkeypatch.setenv('SUPABASE_PUBLISHABLE_KEY', 'sb_publishable_example')
    with second_client(create_app(auth)) as browser:
        browser.app.state.terminal_access.status = Mock(return_value={'available': True, 'message': 'Ready'})
        assert browser.get('/api/user/config').json()['provider'] == 'local'
    monkeypatch.setenv('MYALGO_USER_AUTH', 'supabase')
    with second_client(create_app(auth)) as browser:
        browser.app.state.terminal_access.status = Mock(return_value={'available': True, 'message': 'Ready'})
        assert browser.get('/api/user/config').json()['provider'] == 'supabase'
        assert browser.post('/api/users/login', json={'email': A['email'], 'password': PASSWORD}).status_code == 404


def test_local_workspace_migration_requires_verified_matching_google_identity(accounts):
    client, app, _, _ = accounts
    local = register(client).json()['user']
    client.post('/api/users/workspace', json={'watchlist': ['AAA'], 'preferences': {'sort': 'az'}})
    client.post('/api/users/reports', json={'title': 'Private snapshot'})
    google_identity = {'id': 'b9d87618-ac7c-44d3-8a0d-1e6111eb1e90', 'email': A['email'], 'role': 'user', 'email_verified': True, 'providers': ['google']}
    app.state.users.identity = Mock(return_value=google_identity)
    response = client.get('/api/user/local-migration', headers={'Authorization': 'Bearer verified-google-token'})
    assert response.status_code == 200
    payload = response.json()
    assert payload['status'] == 'migration_available'
    assert payload['workspace'] == {'watchlist': ['AAA'], 'preferences': {'sort': 'az'}}
    assert payload['reports'][0]['title'] == 'Private snapshot'
    assert payload['reports'][0]['snapshot']['watchlist'] == ['AAA']
    assert local['email'] not in response.text

    app.state.users.identity = Mock(return_value={**google_identity, 'email_verified': False})
    rejected = client.get('/api/user/local-migration', headers={'Authorization': 'Bearer unverified-google-token'})
    assert rejected.status_code == 403
    app.state.users.identity = Mock(return_value={**google_identity, 'email': 'other@example.com'})
    missing = client.get('/api/user/local-migration', headers={'Authorization': 'Bearer another-google-token'})
    assert missing.status_code == 200
    assert missing.json() == {'status': 'no_matching_local_account'}
    assert app.state.local_users.workspace(local['id']) == {'watchlist': ['AAA'], 'preferences': {'sort': 'az'}}
    assert len(app.state.local_users.reports(local['id'])) == 1


def test_google_migration_does_not_disclose_unrelated_local_accounts(accounts):
    client, app, _, _ = accounts
    app.state.users.identity = Mock(return_value={
        'id': 'b9d87618-ac7c-44d3-8a0d-1e6111eb1e90', 'email': 'other@example.com',
        'role': 'user', 'email_verified': True, 'providers': ['google'],
    })
    before = client.get('/api/user/local-migration').json()
    register(client)
    after = client.get('/api/user/local-migration').json()
    assert before == after == {'status': 'no_matching_local_account'}


def test_hosted_user_sessions_use_secure_cookies(accounts, monkeypatch):
    client, app, auth, _ = accounts
    monkeypatch.setenv('PUBLIC_APP_URL', 'https://myalgo.example')
    hosted = create_app(auth)
    hosted.state.terminal_access.status = Mock(return_value={"available": True, "message": "Ready"})
    with TestClient(hosted, base_url='https://myalgo.example', headers={'Origin': 'https://myalgo.example'}) as browser:
        response = register(browser)
        assert 'Secure' in response.headers['set-cookie']
        assert browser.get('/api/users/workspace').status_code == 200


def test_historical_workspace_scope_stays_private_when_customer_and_admin_cookies_coexist(accounts):
    browser, app, *_ = accounts
    user = register(browser).json()['user']
    sign_in_owner(browser)
    app.state.backtests.available_stocks = Mock(return_value=[{
        'symbol': 'AAA', 'company_name': 'Alpha', 'instrument_token': 123,
    }])
    browser.headers['X-MyAlgo-Account-Scope'] = 'user'
    with patch('backend.backtests.subprocess.Popen', return_value=SimpleNamespace(pid=os.getpid())):
        result = browser.post('/api/backtests', json={'symbol': 'AAA', 'years': 1})
    assert result.status_code == 202
    identifier = result.json()['job']['id']
    assert app.state.backtests.status(identifier, user['id'])['id'] == identifier
    assert browser.get(f'/api/backtests/{identifier}').status_code == 200
    browser.headers['X-MyAlgo-Account-Scope'] = 'administrator'
    assert browser.get(f'/api/backtests/{identifier}').status_code == 404
    # Explicit tokens take priority and fail closed instead of changing accounts.
    app.state.users.identity = Mock(return_value=None)
    browser.headers['Authorization'] = 'Bearer invalid-token'
    assert browser.get(f'/api/backtests/{identifier}').status_code == 401

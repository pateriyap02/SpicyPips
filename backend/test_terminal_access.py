import datetime as dt
import time
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from kiteconnect import exceptions as kite_errors
import pytest

from backend.admin_access import AdminAccess, Credentials
from backend.main import AuthService, IST, SavedSession, SessionStore, create_app
from backend.local_users import COOKIE as USER_COOKIE
from backend.test_support import EMAIL, PASSWORD, ORIGIN

PAIR = {'api_key': 'ownerkey', 'api_secret': 'ownersecret'}
CUSTOMER = {'email': 'customer@example.com', 'display_name': 'Customer', 'password': 'customer-password-123'}
MARKET = {'summary': {}, 'signals': [], 'stocks': []}


@pytest.fixture
def terminal_gate(tmp_path, monkeypatch):
    monkeypatch.setenv('MYALGO_USER_AUTH', 'local')
    admin_clock = Mock(return_value=time.time())
    auth_clock = Mock(return_value=dt.datetime.now(IST))
    admin = AdminAccess(tmp_path / 'admin/access.sqlite3', secure=False, clock=admin_clock, kite_loader=lambda: dict(PAIR))
    broker = Mock()
    broker.profile.return_value = {'user_shortname': 'Owner'}
    broker.login_url.return_value = 'https://kite.zerodha.com/connect/login?v=3&api_key=ownerkey'
    broker.generate_session.return_value = {'access_token': 'freshserveronlytoken', 'user_shortname': 'Owner'}
    auth = AuthService(SessionStore(tmp_path / 'broker.json'), Mock(return_value=broker), clock=auth_clock)
    app = create_app(auth, admin=admin)
    app.state.terminal.snapshot = Mock(return_value=MARKET)
    with TestClient(app, base_url='http://127.0.0.1:8000', headers={'Origin': ORIGIN}) as owner, TestClient(app, base_url='http://127.0.0.1:8000', headers={'Origin': ORIGIN}) as customer:
        yield owner, customer, app, auth, admin, broker, admin_clock, auth_clock


def saved_connection(auth, now, api_key='ownerkey'):
    auth.store.save(SavedSession(api_key, 'existingserveronlytoken', now, now + dt.timedelta(hours=1), 'Owner'))


def open_market(owner, auth, now):
    saved_connection(auth, now)
    response = owner.post('/api/admin/kite-login', json=PAIR)
    assert response.status_code == 200
    assert owner.get('/api/user/availability').json()['available']


def test_customer_account_login_remains_available_while_market_is_closed(terminal_gate):
    owner, customer, app, auth, admin, broker, _, clock = terminal_gate
    saved_connection(auth, clock())
    assert not customer.get('/api/user/availability').json()['available']
    response = customer.post('/api/users/signup', json=CUSTOMER)
    assert response.status_code == 201
    assert customer.get('/api/users/session').json()['authenticated']
    assert not customer.get('/api/users/session').json()['terminal_available']
    market = customer.get('/api/terminal')
    assert market.status_code == 503 and market.json()['code'] == 'market_closed'
    assert CUSTOMER['password'] not in response.text
    assert app.state.local_users.has_accounts()


def test_public_ticker_is_read_only_aggregate_and_does_not_unlock_terminal(terminal_gate):
    owner, anonymous, app, auth, admin, broker, _, _ = terminal_gate
    response = anonymous.get('/api/public/market-ticker')
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'public, max-age=15, stale-while-revalidate=30'
    payload = response.json()
    assert payload['state'] == 'unavailable'
    assert payload['message'] == 'Kite market quotes are temporarily unavailable.'
    assert set(payload) <= {'state', 'message', 'indices', 'gainers', 'losers', 'fetched_at', 'age_seconds'}
    assert 'ownerkey' not in response.text and 'existingserveronlytoken' not in response.text
    assert anonymous.get('/api/terminal').status_code == 401
    assert anonymous.get('/api/terminal/market-ticker').status_code == 401
    assert anonymous.get('/api/terminal/stocks/AAA').status_code == 401
    assert anonymous.post('/api/terminal/refresh').status_code == 401
    assert broker.quote.call_count == 0


def test_email_password_administrator_login_does_not_unlock_customers(terminal_gate):
    owner, customer, app, auth, admin, broker, _, clock = terminal_gate
    saved_connection(auth, clock())
    admin.create_owner(Credentials(email=EMAIL, password=PASSWORD))
    assert owner.post('/api/admin/login', json={'email': EMAIL, 'password': PASSWORD}).status_code == 200
    assert owner.get('/api/admin/session').json()['authenticated']
    assert not customer.get('/api/user/availability').json()['available']
    assert customer.post('/api/users/signup', json=CUSTOMER).status_code == 201
    assert customer.get('/api/terminal').status_code == 503


def test_api_login_and_verified_saved_connection_unlock_customer_terminal(terminal_gate):
    owner, customer, app, auth, admin, broker, _, clock = terminal_gate
    open_market(owner, auth, clock())
    assert customer.post('/api/users/signup', json=CUSTOMER).status_code == 201
    assert customer.get('/api/users/session').json()['authenticated']
    assert customer.get('/api/users/workspace').status_code == 200
    assert customer.get('/api/terminal').json() == MARKET
    assert customer.get('/api/auth/status').status_code == 401
    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr(app.state.terminal, 'start', Mock(return_value={'id': 'shared-scan', 'state': 'running'}))
        response = customer.post('/api/terminal/refresh')
        assert response.status_code == 202 and response.json()['job']['id'] == 'shared-scan'
    broker.profile.assert_called_once()


def test_api_pair_alone_stays_closed_until_zerodha_callback_completes(terminal_gate):
    owner, customer, app, auth, admin, broker, *_ = terminal_gate
    response = owner.post('/api/admin/kite-login', json=PAIR)
    assert response.status_code == 200 and owner.get('/api/admin/session').json()['authenticated']
    assert not customer.get('/api/user/availability').json()['available']
    assert customer.post('/api/users/signup', json=CUSTOMER).status_code == 201
    flow = parse_qs(urlsplit(response.json()['authorization_url']).query)['flow'][0]
    assert owner.get('/api/auth/authorize', params={'flow': flow}, follow_redirects=False).status_code == 303
    result = owner.get('/api/auth/callback', params={'state': flow, 'request_token': 'freshrequest'}, follow_redirects=False)
    assert result.headers['location'].endswith('kite_login=success')
    assert customer.get('/api/user/availability').json()['available']
    assert customer.post('/api/users/signup', json=CUSTOMER).status_code == 409


def test_admin_logout_closes_market_apis_but_preserves_private_user_access(terminal_gate):
    owner, customer, app, auth, admin, broker, _, clock = terminal_gate
    open_market(owner, auth, clock())
    assert customer.post('/api/users/signup', json=CUSTOMER).status_code == 201
    token = customer.cookies.get(USER_COOKIE)
    assert owner.post('/api/admin/logout').status_code == 200
    assert not customer.get('/api/user/availability').json()['available']
    status = customer.get('/api/users/session').json()
    assert status['authenticated'] and not status['terminal_available'] and status['user'] is not None
    assert customer.cookies.get(USER_COOKIE) == token
    for method, path in [('GET', '/api/terminal'), ('GET', '/api/terminal/export'), ('GET', '/api/terminal/stocks/AAA'), ('GET', '/api/terminal/job'), ('GET', '/api/terminal/market-ticker'), ('POST', '/api/terminal/refresh')]:
        response = customer.request(method, path, json={})
        assert response.status_code == 503 and response.json()['code'] == 'market_closed'
    assert customer.get('/api/users/workspace').status_code == 200
    assert customer.get('/api/users/reports').status_code == 200
    assert customer.post('/api/users/workspace', json={'watchlist': ['AAA']}).status_code == 200
    report = customer.post('/api/users/reports', json={'title': 'Private'})
    assert report.status_code == 201
    assert customer.post('/api/users/reports/any/delete').status_code == 404
    assert customer.post('/api/users/login', json={'email': CUSTOMER['email'], 'password': CUSTOMER['password']}).status_code == 200
    assert customer.post('/api/users/logout').status_code == 200


def test_old_admin_sessions_cannot_accidentally_reopen_gate_after_logout(terminal_gate):
    owner, customer, app, auth, admin, broker, _, clock = terminal_gate
    open_market(owner, auth, clock())
    old_cookie = owner.cookies.get('myalgo_admin')
    assert owner.post('/api/admin/kite-login', json=PAIR).status_code == 200
    assert owner.post('/api/admin/logout').status_code == 200
    owner.cookies.set('myalgo_admin', old_cookie)
    assert owner.get('/api/admin/session').json()['authenticated']
    assert not customer.get('/api/user/availability').json()['available']
    assert owner.post('/api/admin/kite-login', json=PAIR).status_code == 200
    assert customer.get('/api/user/availability').json()['available']


def test_customer_access_resumes_with_private_data_intact_after_admin_reconnects(terminal_gate):
    owner, customer, app, auth, admin, broker, _, clock = terminal_gate
    open_market(owner, auth, clock())
    customer.post('/api/users/signup', json=CUSTOMER)
    assert customer.post('/api/users/workspace', json={'watchlist': ['AAA'], 'preferences': {'sort': 'az'}}).status_code == 200
    owner.post('/api/admin/logout')
    assert customer.get('/api/users/workspace').status_code == 200
    owner.post('/api/admin/kite-login', json=PAIR)
    assert customer.get('/api/users/session').json()['authenticated']
    assert customer.get('/api/users/workspace').json()['watchlist'] == ['AAA']


def test_admin_session_expiry_and_owner_secret_rotation_close_gate(terminal_gate):
    owner, customer, app, auth, admin, broker, admin_clock, clock = terminal_gate
    open_market(owner, auth, clock())
    original_clock = admin_clock.return_value
    admin_clock.return_value += 12 * 3600 + 1
    assert not customer.get('/api/user/availability').json()['available']
    admin_clock.return_value = original_clock
    admin.kite_loader = lambda: {**PAIR, 'api_secret': 'newsecret'}
    assert not customer.get('/api/user/availability').json()['available']


def test_expired_or_wrong_broker_connection_cannot_serve_customers(terminal_gate):
    owner, customer, app, auth, admin, broker, _, clock = terminal_gate
    open_market(owner, auth, clock())
    saved_connection(auth, clock(), api_key='anotherapp')
    assert not customer.get('/api/user/availability').json()['available']
    saved_connection(auth, clock())
    clock.return_value += dt.timedelta(hours=2)
    assert not customer.get('/api/user/availability').json()['available']
    if not app.state.local_users.has_accounts():
        customer.post('/api/users/signup', json=CUSTOMER)
    customer.post('/api/users/logout')
    login = customer.post('/api/users/login', json={'email': CUSTOMER['email'], 'password': CUSTOMER['password']})
    assert login.status_code == 200 and customer.get('/api/terminal').status_code == 503


def test_broker_outage_or_gate_storage_error_fails_closed(terminal_gate):
    owner, customer, app, auth, admin, broker, _, clock = terminal_gate
    open_market(owner, auth, clock())
    auth.verified_at = 0
    broker.profile.side_effect = kite_errors.NetworkException('private broker error ownersecret')
    response = customer.get('/api/user/availability')
    assert not response.json()['available'] and 'ownersecret' not in response.text
    admin.market_api_key = Mock(side_effect=OSError('private path'))
    response = customer.get('/api/user/availability')
    assert not response.json()['available'] and 'private path' not in response.text


def test_supabase_identity_also_requires_admin_market_gate(terminal_gate):
    owner, customer, app, auth, admin, broker, _, clock = terminal_gate
    app.state.users.identity = Mock(return_value={'id': 'provider-user', 'role': 'user'})
    assert customer.get('/api/terminal').status_code == 503
    open_market(owner, auth, clock())
    assert customer.get('/api/terminal').status_code == 200
    owner.post('/api/admin/logout')
    assert customer.get('/api/terminal').status_code == 503


def test_gate_survives_backend_restart_but_broker_file_alone_never_opens_it(terminal_gate):
    owner, customer, app, auth, admin, broker, _, clock = terminal_gate
    saved_connection(auth, clock())
    restarted = create_app(auth, admin=admin)
    with TestClient(restarted, base_url='http://127.0.0.1:8000') as browser:
        assert not browser.get('/api/user/availability').json()['available']
    open_market(owner, auth, clock())
    restarted = create_app(auth, admin=admin)
    with TestClient(restarted, base_url='http://127.0.0.1:8000') as browser:
        assert browser.get('/api/user/availability').json()['available']

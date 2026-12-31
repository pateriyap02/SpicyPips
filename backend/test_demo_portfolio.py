import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from backend.demo_portfolio import DemoBuy, DemoPortfolio
from backend.main import AuthService, SessionStore, create_app
from backend.test_support import sign_in_owner


def stock(price=100, at='2026-11-15T10:00:00+05:30'):
    return {'symbol': 'AAA', 'company_name': 'Alpha', 'quote': {'last_price': price, 'as_of': at},
            'signal': {'extension_target': 130}}


def buy(**kwargs):
    return DemoBuy(symbol='AAA', quantity=10, target_price=110, stop_loss=90,
                   client_order_id=uuid.uuid4(), **kwargs)


@pytest.fixture
def demo(tmp_path):
    terminal = SimpleNamespace(snapshot=Mock(return_value={'stocks': [stock()]}))
    return DemoPortfolio(tmp_path / 'demo.sqlite3', terminal), terminal


def test_market_buy_persists_and_idempotent_retry_never_spends_twice(demo):
    service, terminal = demo
    request = buy()
    first = service.buy('alice', request)
    assert 'cash' not in first and 'available_cash' not in first
    assert first['holdings_value'] == first['invested_value'] == 1000
    assert first['orders'][0]['entry_price'] == 100
    terminal.snapshot.return_value = {'stocks': [stock(120)]}  # A retry keeps the original purchase.
    assert service.buy('alice', request) == first
    assert DemoPortfolio(service.path, terminal).transaction('alice') == first
    assert service.transaction('bob')['orders'] == []


def test_pending_limit_can_be_cancelled_without_a_cash_reserve(demo):
    service, _ = demo
    state = service.buy('alice', buy(order_type='limit', limit_price=95))
    assert state['holdings_value'] == 0
    assert 'reserved_cash' not in state and state['orders'][0]['status'] == 'pending'
    identifier = state['orders'][0]['id']
    with pytest.raises(HTTPException) as denied:
        service.action('bob', identifier, 'cancel')
    assert denied.value.status_code == 404
    state = service.action('alice', identifier, 'cancel')
    assert state['holdings_value'] == 0
    assert state['orders'][0]['status'] == 'cancelled'


def test_limit_buy_waits_for_new_price_and_gets_lower_observed_fill(demo):
    service, terminal = demo
    service.buy('alice', buy(order_type='limit', limit_price=95))
    assert service.sync('alice')['orders'][0]['status'] == 'pending'
    terminal.snapshot.return_value = {'stocks': [stock(94, '2026-11-15T10:01:00+05:30')]}
    state = service.sync('alice')
    assert state['orders'][0]['entry_price'] == 94
    assert state['holdings_value'] == state['invested_value'] == 940
    assert service.sync('alice') == state


def test_limit_gap_below_stop_cancels_instead_of_opening_invalid_plan(demo):
    service, terminal = demo
    service.buy('alice', buy(order_type='limit', limit_price=95))
    terminal.snapshot.return_value = {'stocks': [stock(89, '2026-11-15T10:01:00+05:30')]}
    state = service.sync('alice')
    assert state['holdings_value'] == 0
    assert state['orders'][0]['status'] == 'cancelled'


@pytest.mark.parametrize('break_even', [False, True])
def test_demo_uses_shared_original_target_protection_and_returns(demo, break_even):
    service, terminal = demo
    service.buy('alice', buy(breakeven_at_half_target=break_even))
    terminal.snapshot.return_value = {'stocks': [stock(111, '2026-11-15T10:01:00+05:30')]}
    shifted = service.sync('alice')['orders'][0]
    assert shifted['target_shift_activated'] and shifted['original_target_exit_activated']
    assert shifted['effective_stop_loss'] == (100 if break_even else 90) and shifted['effective_target'] == 130
    terminal.snapshot.return_value = {'stocks': [stock(109, '2026-11-15T10:02:00+05:30')]}
    state = service.sync('alice')
    assert state['orders'][0]['status'] == 'closed'
    assert state['orders'][0]['exit_reason'] == 'original_target_return_gap'
    assert state['orders'][0]['return_pct'] == state['realized_return_pct'] == 9
    assert state['holdings_value'] == 0


def test_manual_close_uses_saved_quote_and_is_idempotent(demo):
    service, terminal = demo
    identifier = service.buy('alice', buy())['orders'][0]['id']
    terminal.snapshot.return_value = {'stocks': [stock(98)]}
    state = service.action('alice', identifier, 'close')
    assert state['holdings_value'] == 0 and state['realized_return_pct'] == -2
    assert service.action('alice', identifier, 'close') == state


def test_demo_extends_at_eighty_percent_and_waits_for_original_target_before_return_exit(demo):
    service, terminal = demo
    service.buy('alice', buy())
    for minute, price in [(1, 108), (2, 107)]:
        terminal.snapshot.return_value = {'stocks': [stock(price, f'2026-11-15T10:0{minute}:00+05:30')]}
        order = service.sync('alice')['orders'][0]
        assert order['status'] == 'open' and order['target_shift_activated']
        assert order['effective_stop_loss'] == 100
        assert not order['original_target_exit_activated']
    terminal.snapshot.return_value = {'stocks': [stock(110, '2026-11-15T10:03:00+05:30')]}
    order = service.sync('alice')['orders'][0]
    assert order['status'] == 'open' and order['original_target_exit_activated']
    terminal.snapshot.return_value = {'stocks': [stock(109, '2026-11-15T10:04:00+05:30')]}
    order = service.sync('alice')['orders'][0]
    assert order['status'] == 'closed' and order['exit_reason'] == 'original_target_return_gap'


def test_concurrent_orders_are_not_limited_by_demo_cash(demo):
    service, _ = demo
    def purchase(_):
        try:
            return service.buy('alice', DemoBuy(symbol='AAA', quantity=600, target_price=110, stop_loss=90,
                client_order_id=uuid.uuid4()))
        except HTTPException as exc:
            return exc.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(purchase, range(2)))
    assert all(isinstance(result, dict) for result in results)
    assert service.transaction('alice')['holdings_value'] == 120000
    assert len(service.transaction('alice')['orders']) == 2


@pytest.mark.parametrize('changes', [{'quantity': 0}, {'quantity': 1.5}, {'target_price': float('nan')},
    {'order_type': 'limit'}, {'order_type': 'market', 'limit_price': 100}, {'stop_loss': .001},
    {'owner': 'someone-else'}, {'order_type': 'real'}])
def test_order_validation_rejects_invalid_or_untrusted_parameters(changes):
    values = {'symbol': 'AAA', 'quantity': 1, 'target_price': 110, 'stop_loss': 90, 'client_order_id': str(uuid.uuid4())}
    with pytest.raises(ValueError):
        DemoBuy.model_validate({**values, **changes})


def test_routes_enforce_authentication_private_ownership_and_origin(tmp_path, monkeypatch):
    auth = AuthService(SessionStore(tmp_path / 'kite_session.json'))
    app = create_app(auth)
    app.state.terminal.snapshot = Mock(return_value={'stocks': [stock()]})
    app.state.users.identity = lambda request: {'id': request.headers['authorization'], 'role': 'user'} if request.headers.get('authorization') else None
    client = TestClient(app, base_url='http://127.0.0.1:8000')
    assert client.get('/api/demo-portfolio').status_code == 401
    client.headers.update({'Authorization': 'Bearer alice', 'Origin': 'http://127.0.0.1:5173'})
    body = buy().model_dump(mode='json')
    response = client.post('/api/demo-portfolio/orders', json=body)
    assert response.status_code == 200
    identifier = response.json()['orders'][0]['id']
    client.headers['Authorization'] = 'Bearer bob'
    assert client.get('/api/demo-portfolio').json()['orders'] == []
    assert client.post(f'/api/demo-portfolio/positions/{identifier}/close').status_code == 404
    client.headers['Origin'] = 'https://untrusted.example'
    assert client.post('/api/demo-portfolio/orders', json=body).status_code == 403
    owner = TestClient(app, base_url='http://127.0.0.1:8000')
    sign_in_owner(owner)
    assert owner.get('/api/demo-portfolio').json()['orders'] == []


def test_local_and_google_users_keep_private_portfolios_even_with_an_admin_cookie(tmp_path, monkeypatch):
    monkeypatch.setenv('MYALGO_USER_AUTH', 'local')
    app = create_app(AuthService(SessionStore(tmp_path / 'kite_session.json')))
    app.state.terminal.snapshot = Mock(return_value={'stocks': [stock()]})
    client = TestClient(app, base_url='http://127.0.0.1:8000')
    sign_in_owner(client)
    response = client.post('/api/users/signup', json={'email': 'alice@example.com',
        'display_name': 'Alice', 'password': 'demo-account-password-123'})
    assert response.status_code == 201
    client.headers['X-MyAlgo-Account-Scope'] = 'user'
    assert client.post('/api/demo-portfolio/orders', json=buy().model_dump(mode='json')).status_code == 200
    assert len(client.get('/api/demo-portfolio').json()['orders']) == 1
    client.headers['X-MyAlgo-Account-Scope'] = 'administrator'
    assert client.get('/api/demo-portfolio').json()['orders'] == []
    # Google credentials select the verified Google identity, even alongside both cookies.
    app.state.users.identity = Mock(return_value={'id': 'verified-google-user', 'role': 'user'})
    client.headers['Authorization'] = 'Bearer verified-provider-token'
    assert client.get('/api/demo-portfolio').json()['orders'] == []
    app.state.users.identity.assert_called()
    guest = TestClient(app, base_url='http://127.0.0.1:8000', headers={'X-MyAlgo-Account-Scope': 'user'})
    app.state.users.identity = Mock(return_value=None)
    assert guest.get('/api/demo-portfolio').status_code == 401


def live_sdk(terminal, quotes):
    import datetime as dt
    sdk = Mock()
    sdk.quote.return_value = quotes
    terminal.auth = SimpleNamespace(store=SimpleNamespace(load=Mock(return_value=SimpleNamespace(
        expires_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1), api_key='test-key', access_token='test-token'))),
        client_factory=Mock(return_value=sdk))
    terminal.latest_run = Mock(return_value=(None, {}))
    terminal.workspace_mapping = Mock(return_value=[{'symbol': 'AAA', 'kite_symbol': 'ALPHA'}])
    return sdk


def test_live_refresh_updates_only_owned_positions_and_preserves_newer_price_on_sync_and_close(demo):
    service, terminal = demo
    service.buy('alice', buy())
    service.buy('bob', buy())
    sdk = live_sdk(terminal, {'NSE:ALPHA': {'last_price': 103, 'last_trade_time': '2026-11-15T10:02:00+05:30'}})
    refreshed = service.refresh_live('alice')
    sdk.quote.assert_called_once_with(['NSE:ALPHA'])
    assert refreshed['holdings_value'] == 1030
    assert refreshed['unrealized_return_pct'] == 3
    assert refreshed['prices_refreshed_at']
    assert service.transaction('bob')['holdings_value'] == 1000
    assert service.sync('alice')['holdings_value'] == 1030
    assert service.action('alice', refreshed['orders'][0]['id'], 'close')['orders'][0]['exit_price'] == 103
    sdk.place_order.assert_not_called()


@pytest.mark.parametrize('quotes', [{}, {'NSE:ALPHA': {'last_price': -1}},
    {'NSE:ALPHA': {'last_price': 103}}, {'NSE:ALPHA': {'last_price': 103, 'timestamp': 'invalid'}}])
def test_failed_live_refresh_preserves_prices_and_hides_broker_details(demo, quotes):
    service, terminal = demo
    before = service.buy('alice', buy())
    live_sdk(terminal, quotes)
    with pytest.raises(HTTPException) as failure:
        service.refresh_live('alice')
    assert failure.value.status_code == 503
    assert service.transaction('alice') == before
    assert 'test-token' not in failure.value.detail


def test_live_refresh_rate_limits_repeated_requests_and_empty_portfolios_skip_kite(demo):
    service, terminal = demo
    sdk = live_sdk(terminal, {'NSE:ALPHA': {'last_price': 103, 'timestamp': '2026-11-15T10:02:00+05:30'}})
    assert service.refresh_live('nobody')['orders'] == []
    sdk.quote.assert_not_called()
    service.buy('alice', buy())
    service.refresh_live('alice')
    with pytest.raises(HTTPException) as failure:
        service.refresh_live('alice')
    assert failure.value.status_code == 429
    assert sdk.quote.call_count == 1


def test_live_refresh_api_requires_authentication_origin_and_market_connection(tmp_path):
    app = create_app(AuthService(SessionStore(tmp_path / 'kite_session.json')))
    client = TestClient(app, base_url='http://127.0.0.1:8000')
    client.headers['Origin'] = 'http://127.0.0.1:5173'
    assert client.post('/api/demo-portfolio/refresh').status_code == 401
    app.state.users.identity = lambda request: {'role': 'user', 'id': 'alice'}
    client.headers['Authorization'] = 'Bearer test'
    app.state.terminal_access.status = Mock(return_value={'available': False})
    assert client.post('/api/demo-portfolio/refresh').status_code == 503
    app.state.terminal_access.status.return_value = {'available': True}
    app.state.demo_portfolio.refresh_live = Mock(return_value={'orders': []})
    assert client.post('/api/demo-portfolio/refresh').status_code == 200
    client.headers['Origin'] = 'https://untrusted.example'
    assert client.post('/api/demo-portfolio/refresh').status_code == 403
    assert app.state.demo_portfolio.refresh_live.call_count == 1


def test_demo_database_has_private_filesystem_permissions(demo):
    service, _ = demo
    service.transaction('alice')
    assert service.path.stat().st_mode & 0o777 == 0o600
    assert service.path.parent.stat().st_mode & 0o777 == 0o700



def test_holding_periods_use_indian_calendar_days_from_actual_fill_and_include_overlaps():
    base = {'quantity': 1, 'entry_price': 100, 'mark_price': 100, 'exit_price': 110}
    state = {'orders': [
        {**base, 'id': 'open', 'status': 'open', 'filled_at': '2026-11-13T20:00:00Z'},
        {**base, 'id': 'closed', 'status': 'closed', 'filled_at': '2026-11-13T04:00:00Z', 'closed_at': '2026-11-16T04:00:00Z'},
        {**base, 'id': 'same-day', 'status': 'closed', 'filled_at': '2026-11-16T04:00:00Z', 'closed_at': '2026-11-16T05:00:00Z'},
        {**base, 'id': 'pending', 'status': 'pending', 'created_at': '2020-01-01T00:00:00Z'},
        {**base, 'id': 'cancelled', 'status': 'cancelled', 'created_at': '2020-01-01T00:00:00Z'},
    ]}
    # 20:00 UTC is the next calendar day in India.
    result = DemoPortfolio.public(state, as_of=dt.datetime.fromisoformat('2026-11-16T20:00:00Z'))
    assert {order['id']: order['holding_days'] for order in result['orders']} == {
        'open': 3, 'closed': 3, 'same-day': 0, 'pending': None, 'cancelled': None}
    assert result['total_holding_days'] == 6
    assert result['average_holding_days'] == 2
    assert all('holding_days' not in order for order in state['orders'])
    later = DemoPortfolio.public(state, as_of=dt.datetime.fromisoformat('2026-11-17T20:00:00Z'))
    assert next(order for order in later['orders'] if order['id'] == 'closed')['holding_days'] == 3
    assert next(order for order in later['orders'] if order['id'] == 'open')['holding_days'] == 4


@pytest.mark.parametrize('filled_at', [None, 'invalid', '2026-12-01T00:00:00Z'])
def test_missing_or_invalid_fill_dates_do_not_invent_holding_statistics(filled_at):
    result = DemoPortfolio.public({'orders': [{'status': 'open', 'filled_at': filled_at,
        'entry_price': 100, 'mark_price': 100, 'quantity': 1}]},
        as_of=dt.datetime.fromisoformat('2026-11-16T00:00:00Z'))
    assert result['orders'][0]['holding_days'] is None
    assert result['total_holding_days'] is None
    assert result['average_holding_days'] is None


def test_empty_portfolio_has_zero_total_days_and_no_average():
    result = DemoPortfolio.public({'orders': []})
    assert result['total_holding_days'] == 0
    assert result['average_holding_days'] is None


def test_whole_portfolio_return_combines_open_and_closed_pnl_by_actual_entry_value():
    result = DemoPortfolio.public({'orders': [
        {'status': 'closed', 'quantity': 10, 'entry_price': 100, 'exit_price': 110},
        {'status': 'open', 'quantity': 1, 'entry_price': 200, 'mark_price': 180},
        {'status': 'pending', 'quantity': 10000, 'limit_price': 100},
        {'status': 'cancelled', 'quantity': 10000, 'entry_price': 100},
    ]})
    assert result['total_entry_value'] == 1200
    assert result['total_return_pct'] == pytest.approx(80 / 1200 * 100)
    assert result['return_history'] == []  # No invented past valuations.


def test_return_history_keeps_latest_daily_snapshot_and_remains_private_and_persistent(demo, monkeypatch):
    import backend.demo_portfolio as module
    service, terminal = demo
    real_datetime = dt.datetime
    observed = real_datetime.fromisoformat('2026-11-15T20:00:00Z')  # 16 November in India.
    class Clock(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return observed.astimezone(tz) if tz else observed.replace(tzinfo=None)
    monkeypatch.setattr(module, 'dt', SimpleNamespace(datetime=Clock, timezone=dt.timezone, date=dt.date))
    first = service.buy('alice', buy(breakeven_at_half_target=False, target_shift_after_first_target=False))
    assert len(first['return_history']) == 1
    assert first['return_history'][0]['date'] == '2026-11-16'
    assert first['return_history'][0]['return_pct'] == 0
    terminal.snapshot.return_value = {'stocks': [stock(103, '2026-11-16T10:00:00+05:30')]}
    updated = service.sync('alice')
    assert len(updated['return_history']) == 1
    assert updated['return_history'][0]['return_pct'] == 3
    observed = real_datetime.fromisoformat('2026-11-16T20:00:00Z')
    terminal.snapshot.return_value = {'stocks': [stock(104, '2026-11-17T10:00:00+05:30')]}
    updated = service.sync('alice')
    assert [(point['date'], point['return_pct']) for point in updated['return_history']] == [
        ('2026-11-16', 3), ('2026-11-17', 4)]
    assert DemoPortfolio(service.path, terminal).transaction('alice')['return_history'] == updated['return_history']
    assert service.transaction('bob')['return_history'] == []
    closed = service.action('alice', updated['orders'][0]['id'], 'close')
    assert closed['total_return_pct'] == 4
    assert closed['return_history'] == updated['return_history']

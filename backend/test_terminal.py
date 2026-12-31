from backend.test_support import sign_in_owner
import datetime as dt
import io
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import breakout_algo as algo
from backend.main import create_app
from backend.terminal import TerminalService
from backend.scan_worker import SDKMarketClient


@pytest.fixture
def terminal(tmp_path):
    auth = SimpleNamespace(status=Mock(return_value=SimpleNamespace(connected=True)),
                           store=SimpleNamespace(path=tmp_path / 'private-session.json'))
    service = TerminalService(auth, tmp_path)
    run = tmp_path / 'results/20261107_100000'
    run.mkdir(parents=True)
    report = {'status': 'complete', 'completed_at': '2026-11-07T10:00:00+05:30',
              'downloaded_stocks': 2, 'signal_count': 1, 'latest_market_session': '2026-11-06',
              'actual_signal_sessions': 20, 'errors': [], 'exclusions': [], 'coverage': []}
    algo.write_json(run / 'run.json', report)
    members = [{'symbol': 'AAA', 'company_name': 'Alpha', 'isin': 'ine466l01038', 'instrument_token': 1, 'series': 'EQ'},
               {'symbol': 'BBB', 'company_name': 'Beta', 'instrument_token': 2, 'series': 'EQ'}]
    algo.write_csv(run / 'universe_mapping.csv', list(members[0]), members)
    signal = {'Stock name': 'AAA', 'Entry price': '105.00', 'Stop loss': '100.00', 'Target price': '112.50',
              'signal_date': '2026-11-06', 'company_name': 'Alpha', 'scenario': '6.1 resistance breakout',
              'observed_outcome': 'neither touched in subsequent downloaded candles', 'risk_reward': '1.5'}
    algo.write_csv(run / 'signals_audit.csv', list(signal), [signal])
    algo.write_csv(run / 'signals.csv', algo.OUTPUT_COLUMNS, [signal])
    for member in members:
        algo.write_json(tmp_path / f"data_cache/daily/{member['symbol']}_{member['instrument_token']}.json",
                        {'candles': [['2026-11-05', 100, 105, 99, 100, 1000], ['2026-11-06', 101, 108, 100, 105, 1200]]})
    return service, run, report


def test_snapshot_contains_full_universe_and_ranked_signal_fields(terminal):
    service, run, report = terminal
    result = service.snapshot()
    assert len(result['stocks']) == 2
    assert result['summary']['selected_count'] == 1
    assert result['signals'][0]['entry'] == 105
    assert result['signals'][0]['outcome_state'] == 'unresolved'
    assert result['stocks'][0]['quote']['change_pct'] == pytest.approx(5)
    assert result['stocks'][0]['quote']['source'] == 'daily_close'
    assert result['stocks'][0]['isin'] == 'INE466L01038'
    assert result['stocks'][1]['isin'] == ''
    assert not result['stocks'][1]['selected']


def test_latest_run_is_selected_by_completion_time_not_name(terminal):
    service, run, report = terminal
    older = service.root / 'results/scan_old_prefix'
    older.mkdir()
    algo.write_json(older / 'run.json', {**report, 'completed_at': '2026-11-01T10:00:00+05:30'})
    (older / 'signals_audit.csv').write_text('Stock name\n')
    assert service.latest_run()[0] == run


def test_running_scan_does_not_replace_completed_results(terminal):
    service, run, report = terminal
    newer = service.root / 'results/scan_new'
    newer.mkdir()
    algo.write_json(newer / 'run.json', {**report, 'status': 'fetching', 'completed_at': '2027-01-01T10:00:00+05:30'})
    (newer / 'signals_audit.csv').write_text('Stock name\n')
    assert service.latest_run()[0] == run


def test_chart_contains_only_universe_stock_candles(terminal):
    service, run, report = terminal
    result = service.stock_detail('AAA', 90)
    assert len(result['candles']) == 2
    assert result['signal']['target'] == 112.5
    assert result['quote']['last_price'] == 105
    assert result['quote']['source'] == 'daily_close'
    assert result['isin'] == 'INE466L01038'


def test_stock_logo_validates_isin_and_caches_verified_provider_svg(terminal):
    service, _, _ = terminal
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><circle cx="16" cy="16" r="12"/></svg>'
    metadata_response = io.BytesIO(b'{"ticker":"NSE:AAA"}')
    metadata_response.status = 200
    svg_response = io.BytesIO(svg)
    svg_response.status = 200
    with patch('backend.terminal.urllib.request.urlopen', side_effect=[metadata_response, svg_response]) as urlopen:
        result = service.stock_logo('ine466l01038')
        assert result.media_type == 'image/svg+xml'
        assert result.body == svg
        assert result.headers['cache-control'] == 'public, max-age=86400'
        assert urlopen.call_count == 2
        cached = service.stock_logo('INE466L01038')
        assert cached.body == svg
        assert result.headers['content-security-policy'].startswith("sandbox; default-src 'none'")
        assert cached.headers['content-security-policy'] == result.headers['content-security-policy']
        assert urlopen.call_count == 2

    with patch('backend.terminal.urllib.request.urlopen') as urlopen:
        with pytest.raises(HTTPException) as error:
            service.stock_logo('../../private')
        assert error.value.status_code == 404
        urlopen.assert_not_called()
    with pytest.raises(HTTPException) as exc:
        service.stock_detail('../../credentials', 90)
    assert exc.value.status_code == 404


def test_company_logo_image_route_allows_img_load_without_auth_headers(terminal):
    service, _, _ = terminal
    app = create_app(service.auth)
    app.state.terminal.root = service.root
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"></svg>'
    metadata_response = io.BytesIO(b'{"ticker":"NSE:AAA"}')
    metadata_response.status = 200
    svg_response = io.BytesIO(svg)
    svg_response.status = 200
    with TestClient(app, base_url='http://127.0.0.1:8000') as client:
        with patch('backend.terminal.urllib.request.urlopen', side_effect=[metadata_response, svg_response]) as urlopen:
            result = client.get('/api/terminal/company-logo/INE466L01038')
    assert result.status_code == 200
    assert result.headers['content-type'].startswith('image/svg+xml')
    assert result.content == svg
    assert urlopen.call_count == 2


def test_stock_detail_includes_allowlisted_latest_quote(terminal):
    service, run, report = terminal
    algo.write_json(service.root / 'data_cache/terminal/quotes.json', {'stocks': {'AAA': {
        'last_price': 106, 'previous_close': 104, 'change_pct': 1.92, 'volume': 2000,
        'as_of': '2026-11-12T09:30:00+05:30', 'source': 'kite_quote',
        'access_token': 'mustnotleavebackend'}}})

    result = service.stock_detail('AAA', 90)
    assert result['quote'] == {
        'last_price': 106, 'previous_close': 104, 'change_pct': 1.92,
        'volume': 2000, 'as_of': '2026-11-12T09:30:00+05:30', 'source': 'kite_quote'}
    assert 'access_token' not in json.dumps(result)


def test_quote_allowlist_omits_unexpected_private_fields(terminal):
    service, run, report = terminal
    algo.write_json(service.root / 'data_cache/terminal/quotes.json', {'stocks': {'AAA': {
        'last_price': 106, 'source': 'kite_quote', 'access_token': 'mustnotleavebackend'}}})
    text = json.dumps(service.snapshot())
    assert 'mustnotleavebackend' not in text and 'access_token' not in text


def test_market_ticker_uses_real_index_and_universe_quotes_without_credentials(terminal):
    service, run, report = terminal
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    timestamp = dt.datetime.now(ist).isoformat()
    quotes = {
        'NSE:NIFTY 50': {'last_price': 25000, 'ohlc': {'close': 24800}, 'timestamp': timestamp},
        'BSE:SENSEX': {'last_price': 82000, 'ohlc': {'close': 81500}, 'timestamp': timestamp},
        'NSE:NIFTY BANK': {'last_price': 55000, 'ohlc': {'close': 54500}, 'timestamp': timestamp},
        'NSE:AAA': {'last_price': 105, 'ohlc': {'close': 100}, 'timestamp': timestamp},
        'NSE:BBB': {'last_price': 90, 'ohlc': {'close': 100}, 'timestamp': timestamp},
    }

    class QuoteClient:
        def __init__(self, **kwargs):
            self.api_key = kwargs['api_key']

        def set_access_token(self, token):
            self.access_token = token

        def quote(self, instruments):
            return {key: quotes[key] for key in instruments if key in quotes}

    session = SimpleNamespace(api_key='private-key', access_token='private-token',
                              expires_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1))
    service.auth = SimpleNamespace(
        status=Mock(return_value=SimpleNamespace(connected=True)),
        store=SimpleNamespace(load=Mock(return_value=session)),
        client_factory=QuoteClient,
    )
    result = service.market_ticker()
    assert [row['label'] for row in result['indices']] == ['Nifty', 'Sensex', 'Bank Nifty']
    assert result['indices'][0]['last_price'] == 25000
    assert result['gainers'][0]['symbol'] == 'AAA'
    assert result['losers'][0]['symbol'] == 'BBB'
    assert result['source'] == 'kite_quote'
    assert 'private-key' not in json.dumps(result) and 'private-token' not in json.dumps(result)


def test_public_ticker_allowlists_aggregated_quote_fields(terminal):
    service, _, _ = terminal
    service.ticker_snapshot = {
        'indices': [{'symbol': 'NIFTY 50', 'label': 'Nifty', 'last_price': 25000,
                     'previous_close': 24800, 'change_pct': 0.8, 'as_of': '2026-11-13T10:30:00+05:30',
                     'access_token': 'private-token'}],
        'gainers': [{'symbol': 'AAA', 'label': 'AAA', 'company_name': 'Private company metadata',
                     'last_price': 105, 'change_pct': 5, 'customer_email': 'private@example.com'}],
        'losers': [], 'fetched_at': '2026-11-13T10:30:00+05:30', 'api_secret': 'private-secret',
    }
    service.ticker_last_attempt = time.monotonic()
    payload = service.public_market_ticker()
    assert payload['indices'] == [{'symbol': 'NIFTY 50', 'label': 'Nifty', 'last_price': 25000,
                                   'change_pct': 0.8, 'previous_close': 24800,
                                   'as_of': '2026-11-13T10:30:00+05:30'}]
    assert payload['gainers'] == [{'symbol': 'AAA', 'label': 'AAA', 'last_price': 105, 'change_pct': 5}]
    assert set(payload) <= {'state', 'message', 'indices', 'gainers', 'losers', 'fetched_at', 'age_seconds'}
    assert 'private-token' not in json.dumps(payload)
    assert 'private@example.com' not in json.dumps(payload)
    assert 'private-secret' not in json.dumps(payload)


def test_refresh_requires_a_valid_session(terminal):
    service, run, report = terminal
    service.auth.status.return_value = SimpleNamespace(connected=False, state='expired', message='Reconnect to Kite.')
    with patch('backend.terminal.subprocess.Popen') as spawn, pytest.raises(HTTPException) as exc:
        service.start(20)
    assert exc.value.status_code == 401
    spawn.assert_not_called()


def test_refresh_uses_detached_worker_without_credentials_in_arguments(terminal):
    service, run, report = terminal
    with patch('backend.terminal.subprocess.Popen', return_value=SimpleNamespace(pid=os.getpid())) as spawn:
        job = service.start(10, False, True)
        repeated = service.start(10, False, True)
    assert job['id'] == repeated['id']
    assert job['strategy'] == {'breakeven_at_half_target': False,
                               'target_shift_after_first_target': True}
    assert spawn.call_count == 1
    args, kwargs = spawn.call_args
    assert 'backend.scan_worker' in args[0]
    assert '--request-token' not in args[0]
    assert kwargs['start_new_session'] is True
    assert kwargs['env']['KITE_SESSION_PATH'] == str(service.auth.store.path)


def test_recreated_service_recovers_running_job_and_progress(terminal):
    service, run, report = terminal
    folder = service.jobs / '20261107_100000_job'
    folder.mkdir(parents=True)
    algo.write_json(folder / 'job.json', {'id': 'job', 'state': 'running',
        'started_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'run_name': run.name})
    (folder / 'worker.pid').write_text(str(os.getpid()))
    algo.write_json(run / 'run.json', {**report, 'status': 'fetching', 'coverage': [{'symbol': 'AAA'}],
                                      'universe': {'mapped': 2}})
    restarted = TerminalService(service.auth, service.root)
    job = restarted.current_job()
    assert job['state'] == 'running' and job['completed'] == 1 and job['total'] == 2


def test_sdk_adapter_uses_daily_cash_historical_endpoint():
    sdk = Mock()
    sdk.historical_data.return_value = [{'date': dt.datetime(2026, 11, 6), 'open': 100, 'high': 110,
                                         'low': 99, 'close': 105, 'volume': 1000}]
    client = SDKMarketClient(sdk)
    result = client.request('/instruments/historical/123/day', {'from': '2026-11-01', 'to': '2026-11-06'})
    sdk.historical_data.assert_called_once_with(123, '2026-11-01', '2026-11-06', 'day', continuous=False, oi=False)
    assert result['candles'][0][4] == 105


def test_restricted_observer_does_not_mark_existing_worker_dead(terminal):
    service, run, report = terminal
    folder = service.jobs / '20261107_100000_job'
    folder.mkdir(parents=True)
    algo.write_json(folder / 'job.json', {'id': 'job', 'state': 'running',
        'started_at': (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)).isoformat(), 'run_name': run.name})
    (folder / 'worker.pid').write_text(str(os.getpid()))
    with patch('backend.terminal.os.kill', side_effect=PermissionError):
        assert service.current_job()['state'] == 'running'


def test_http_export_keeps_exact_required_four_columns(terminal):
    service, run, report = terminal
    app = create_app(service.auth)
    # Routes capture a service; replace its paths with this isolated fixture.
    app.state.terminal.root = service.root
    app.state.terminal.jobs = service.jobs
    with TestClient(app, base_url='http://127.0.0.1:8000') as client:
        sign_in_owner(client)
        result = client.get('/api/terminal/export')
        assert result.status_code == 200
        assert result.text.splitlines()[0] == 'Stock name,Entry price,Stop loss,Target price'
        assert result.headers['cache-control'] == 'no-store'


def test_expanded_mapping_is_visible_while_older_signal_report_requires_refresh(terminal):
    service, run, report = terminal
    algo.write_json(run/'run.json', {**report, 'universe': {'index': 'Nifty 500', 'constituents': 500}})
    members = service.mapping(run)
    members.append({**members[0], 'symbol': 'NEW750', 'instrument_token': 3})
    algo.write_json(service.root/'data_cache/universe_metadata.json', {'index': algo.UNIVERSE_NAME, 'constituents': 753, 'mapped': 3, 'unmapped': [{'symbol': 'UNMAPPED'}]})
    algo.write_csv(service.root/'data_cache/universe_mapping.csv', list(members[0]), members)
    value = service.snapshot()
    assert value['summary']['configured_universe'] == 'Nifty Total Market'
    assert value['summary']['universe'] == 'Nifty 500'
    assert value['summary']['needs_universe_refresh'] is True
    assert value['summary']['source_constituent_count'] == 753
    assert 'NEW750' in {item['symbol'] for item in value['stocks']}
    assert service.stock_detail('NEW750', 90)['symbol'] == 'NEW750'


def test_logo_symbol_lookup_uses_known_mapping_and_rejects_unknown_symbols(terminal):
    service, _, _ = terminal
    with patch.object(service, 'stock_logo', return_value='logo') as logo:
        assert service.stock_logo_by_symbol('AAA') == 'logo'
        logo.assert_called_once_with('ine466l01038')
        for symbol in ['UNKNOWN', '../../private', 'BBB']:
            with pytest.raises(HTTPException) as error:
                service.stock_logo_by_symbol(symbol)
            assert error.value.status_code == 404
        assert logo.call_count == 1


def test_public_symbol_logo_route_resolves_saved_reports_without_an_isin(terminal):
    service, _, _ = terminal
    app = create_app(service.auth)
    app.state.terminal.root = service.root
    from fastapi.responses import Response
    with TestClient(app, base_url='http://127.0.0.1:8000') as client, \
         patch.object(app.state.terminal, 'stock_logo', return_value=Response(b'<svg/>', media_type='image/svg+xml')) as logo:
        assert client.get('/api/terminal/company-logo/by-symbol/AAA').status_code == 200
        assert client.get('/api/terminal/company-logo/by-symbol/UNKNOWN').status_code == 404
        logo.assert_called_once_with('ine466l01038')


def test_public_logo_isin_must_belong_to_known_universe_before_any_remote_fetch(terminal):
    service, _, _ = terminal
    with patch('backend.terminal.urllib.request.urlopen') as request:
        with pytest.raises(HTTPException) as error:
            service.stock_logo_by_isin('INE000A01010')
        assert error.value.status_code == 404
        request.assert_not_called()
    service.stock_logo = Mock(return_value='known logo')
    assert service.stock_logo_by_isin('ine466l01038') == 'known logo'

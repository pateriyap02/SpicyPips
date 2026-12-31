import datetime as dt
import os
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.high_probability import HighProbabilityRequest, HighProbabilityService, matching_signals, select_weekly_signals, signal_history, SELECTION_POLICY, WeeklyManagement
from backend.main import create_app, SavedSession, SessionStore
from backend.high_probability_worker import run
from backend.terminal import read_json
from backend.test_backtests import bar, signal
from backend.backtest import BacktestRequest, simulate_trade
from backend.test_support import sign_in_owner
import breakout_algo as algo
from trade_management import BREAKEVEN_RULE_VERSION


def sample(pnl, exit_date):
    trade, _, _ = simulate_trade([bar(0), bar(1, h=111)], 0, signal(), BacktestRequest(symbol='AAA'), .05)
    return {**trade, 'net_pnl': pnl, 'exit_date': exit_date}


def report():
    return {'trades': [sample(255, '2026-11-01'), sample(-5, '2026-11-02'),
        {'symbol': 'AAA', 'signal_date': '2026-11-08', 'status': 'pending', 'signal_reward_risk': 2}]}


def test_weekly_defaults_and_legacy_strict_boundaries():
    defaults = HighProbabilityRequest()
    assert (defaults.years, defaults.days, defaults.win_rate_above,
            defaults.profit_factor_above, defaults.min_closed_trades, defaults.reward_risk) == (5, 7, 30, 1, 5, 2)
    # Keep the Original preset's strict filter semantics testable separately.
    request = HighProbabilityRequest(profit_factor_above=50, min_closed_trades=1)
    end = dt.date(2026, 11, 14)
    assert len(matching_signals(report(), request, end)) == 1
    for key, value in [('profit_factor_above', 51), ('win_rate_above', 50),
                       ('reward_risk', 2.1), ('days', 6), ('min_closed_trades', 3)]:
        assert not matching_signals(report(), request.model_copy(update={key: value}), end)


def test_undefined_ratios_future_outcomes_skipped_and_actual_entry_reward_risk():
    data = report()
    data['trades'][1]['exit_date'] = '2026-11-08'  # not known before this signal
    assert not matching_signals(data, HighProbabilityRequest(), dt.date(2026, 11, 14))
    data = report()
    data['trades'][-1].update(entry_price=101, planned_reward_risk=1.9, status='open')
    assert not matching_signals(data, HighProbabilityRequest(), dt.date(2026, 11, 14))
    data['trades'][-1].update(status='skipped', planned_reward_risk=3)
    assert not matching_signals(data, HighProbabilityRequest(), dt.date(2026, 11, 14))


@pytest.mark.parametrize('payload', [{'days': 0}, {'years': 4}, {'win_rate_above': 101}, {'profit_factor_above': float('inf')}, {'reward_risk': 0}])
def test_validation(payload):
    with pytest.raises(ValueError):
        HighProbabilityRequest(**payload)


def test_api_routes_deduplication_and_private_ownership(tmp_path):
    auth = SimpleNamespace(status=Mock(return_value=SimpleNamespace(connected=True)), store=SimpleNamespace(path=tmp_path/'session'))
    app = create_app(auth)
    service = app.state.high_probability
    service.root, service.jobs = tmp_path, tmp_path/'data_cache/high_probability/jobs'
    with TestClient(app, base_url='http://127.0.0.1:8000') as client:
        assert client.get('/api/backtests/high-probability').status_code == 401
        sign_in_owner(client)
        assert client.get('/api/backtests/high-probability').json() == {'jobs': []}
        with patch('backend.high_probability.subprocess.Popen', return_value=SimpleNamespace(pid=os.getpid())) as spawn:
            first = client.post('/api/backtests/high-probability', json={})
            assert first.status_code == 202
            identifier = first.json()['job']['id']
            assert client.post('/api/backtests/high-probability', json={}).json()['job']['id'] == identifier
            assert client.post('/api/backtests/high-probability', json={'days': 8}).status_code == 409
            assert spawn.call_count == 1
            assert client.get(f'/api/backtests/high-probability/{identifier}/result').status_code == 409
        with pytest.raises(HTTPException) as error:
            service.status(identifier, 'another-account')
        assert error.value.status_code == 404
        assert client.post('/api/backtests/high-probability', json={'days': 0}).status_code == 422


def test_worker_uses_chosen_target_reports_partial_coverage_and_saves_matches(tmp_path, monkeypatch):
    now = algo.now_ist()
    store = SessionStore(tmp_path/'session')
    store.save(SavedSession('fakekey', 'faketoken', now, now + dt.timedelta(days=1)))
    monkeypatch.setenv('KITE_SESSION_PATH', str(store.path))
    auth = SimpleNamespace(status=Mock(return_value=SimpleNamespace(connected=True)), store=store)
    service = HighProbabilityService(auth, tmp_path)
    with patch('backend.high_probability.subprocess.Popen', return_value=SimpleNamespace(pid=os.getpid())):
        job = service.start(HighProbabilityRequest(min_closed_trades=1))
    folder = service.jobs/job['id']
    saved = read_json(folder/'job.json')
    saved['through'] = '2026-11-14'
    algo.write_json(folder/'job.json', saved)
    instruments = [{'symbol': 'AAA', 'instrument_token': 1, 'tick_size': .05}]
    data = {**report(), 'period': {'first_eligible_session': '2024-11-14', 'history_through': '2026-11-14'}}
    with patch('backend.high_probability_worker.algo.prepare_universe', return_value=(instruments, {'constituents': 2}, [{'symbol': 'BBB'}])), \
         patch('backend.high_probability_worker.algo.fetch_history', return_value=([], None)), \
         patch('backend.high_probability_worker.analyze', return_value=data) as analyze:
        assert run(job['id'], root=tmp_path, client_factory=Mock(return_value=Mock())) == 0
        assert analyze.call_args.args[2].strategy['reward_risk'] == 2
    result = service.result(job['id'])
    assert result['run_status'] == 'partial' and result['error_count'] == 1
    assert result['analyzed_count'] == 1 and len(result['signals']) == 1
    assert service.status(job['id'])['completed'] == 2


def test_prescan_publishes_only_defaults_and_latest_actual_trading_day(tmp_path):
    service = HighProbabilityService(None, tmp_path)
    folder = service.jobs / ('a' * 32)
    folder.mkdir(parents=True)
    algo.write_json(folder/'job.json', {'id': folder.name, 'state': 'complete',
        'request': HighProbabilityRequest().model_dump(), 'through': '2026-11-14', 'owner_id': 'private-account'})
    algo.write_json(folder/'history/daily/AAA_1.json', {'candles': [['2026-11-13', 1, 1, 1, 1, 1]]})
    algo.write_json(folder/'result.json', {'id': 'private-id', 'universe': {'index': 'Nifty Total Market', 'constituents': 753},
        'selection_policy': SELECTION_POLICY, 'management_rule_version': BREAKEVEN_RULE_VERSION, 'weekly_limit': 5,
        'settings': HighProbabilityRequest().model_dump(), 'analyzed_count': 500, 'error_count': 1,
        'run_status': 'partial', 'errors': [{'symbol': 'BBB', 'reason': 'Incomplete history'}],
        'signals': [{'symbol': 'AAA', 'signal_date': '2026-11-13'}, {'symbol': 'OLD', 'signal_date': '2026-11-12'}]})
    with patch('backend.high_probability.latest_weekday_cutoff', return_value=dt.date(2026, 11, 13)):
        service.refresh_prescan()
        state = service.prescanned()
    assert state['state'] == 'ready'
    assert state['report']['through'] == '2026-11-13'
    assert [row['symbol'] for row in state['report']['signals']] == ['AAA', 'OLD']
    assert 'owner_id' not in state['report'] and 'id' not in state['report']
    assert state['report']['run_status'] == 'partial'


def test_legacy_management_shortlist_requires_refresh_without_rewriting_snapshot(tmp_path):
    service = HighProbabilityService(None, tmp_path)
    cached = {'snapshot_id': 'a' * 32, 'settings': service.prescan_settings().model_dump(),
        'selection_policy': SELECTION_POLICY, 'management_rule_version': 'half-target-breakeven-v2',
        'universe': {'index': 'Nifty Total Market'}, 'checked_through': '2099-01-01', 'signals': []}
    path = service.prescan_cache_path()
    algo.write_json(path, cached)
    result = service.prescanned()
    assert result['state'] == 'waiting' and result['management_update_required']
    assert read_json(path) == cached


def test_prescan_does_not_publish_custom_filters_and_queues_shared_job(tmp_path):
    auth = SimpleNamespace(status=Mock(return_value=SimpleNamespace(connected=True)), store=SimpleNamespace(path=tmp_path/'session'))
    service = HighProbabilityService(auth, tmp_path)
    folder = service.jobs / ('b' * 32)
    folder.mkdir(parents=True)
    algo.write_json(folder/'job.json', {'id': folder.name, 'state': 'complete',
        'request': HighProbabilityRequest(profit_factor_above=2).model_dump(), 'through': '2099-01-01'})
    with patch('backend.high_probability.subprocess.Popen', return_value=SimpleNamespace(pid=os.getpid())):
        service.refresh_prescan()
    shared = [read_json(path) for path in service.jobs.glob('*/job.json') if path.parent != folder]
    assert len(shared) == 1 and shared[0]['shared_prescan'] is True
    assert shared[0]['request'] == HighProbabilityRequest().model_dump()
    assert not (tmp_path/'data_cache/high_probability/prescanned.json').exists()
    assert all(job['id'] != shared[0]['id'] for job in service.recent())


def test_new_selection_uses_rolling_history_for_both_strategy_profiles():
    data = report()
    for trade in data['trades'][:-1]:
        trade['signal_date'] = '2024-01-01'
        trade['exit_date'] = '2024-02-01'
    end = dt.date(2026, 11, 14)
    assert not matching_signals(data, HighProbabilityRequest(profile='original', years=1), end)
    assert not matching_signals(data, HighProbabilityRequest(profile='balanced', years=1), end)


def test_profiles_and_defaults_are_explicit_and_isolated(tmp_path):
    auth = SimpleNamespace(status=Mock(return_value=SimpleNamespace(connected=True)), store=SimpleNamespace(path=tmp_path/'session'))
    app = create_app(auth)
    with TestClient(app, base_url='http://127.0.0.1:8000') as client:
        sign_in_owner(client)
        response = client.get('/api/backtests/high-probability/options')
        assert response.status_code == 200
        choices = response.json()
        assert choices['defaults']['profile'] == 'original'
        profiles = {item['id']: item for item in choices['presets']}
        assert profiles['weekly_top5']['settings'] == choices['defaults']
        assert profiles['original']['settings']['years'] == 2
        assert choices['selection']['weekly_limit'] == 5
        assert profiles['balanced']['status'] == 'failed_validation'
        assert profiles['balanced']['settings']['profile'] == 'balanced'
        assert choices['calibration']['validation']['profit_factor_r'] < 1


def saved_log_source(tmp_path, *, user_id='alice', profile='balanced'):
    service = HighProbabilityService(None, tmp_path)
    identifier = 'c' * 32
    folder = service.jobs / identifier
    request = HighProbabilityRequest(profile=profile, years=3, reward_risk=2.5, fee_bps=12,
        slippage_bps=7, min_closed_trades=3, win_rate_above=40, profit_factor_above=1.5,
        strategy={'volume_multiple': .8, 'body_multiple': 1., 'breakeven_at_half_target': False,
                  'target_shift_after_first_target': True})
    strategy = vars(algo.StrategyConfig(**{**request.strategy, 'reward_risk': request.reward_risk}))
    instrument = {'symbol': 'AAA', 'company_name': 'Alpha', 'instrument_token': '123', 'tick_size': '.05'}
    match = {'symbol': 'AAA', 'company_name': 'Alpha', 'signal_date': '2026-11-13',
        'win_rate_pct': 60, 'profit_factor': 2.5, 'closed_trades': 10, 'reward_risk': 2.7, 'signal_price': 100, 'stop_loss': 95, 'target': 110}
    job = {'id': identifier, 'state': 'complete', 'through': '2026-11-14',
        'request': request.model_dump(), 'owner_id': service.owner_key(user_id)}
    result = {'id': identifier, 'settings': request.model_dump(), 'strategy': strategy,
        'through': '2026-11-14', 'from': '2026-11-08', 'universe': {'index': 'Nifty Total Market', 'constituents': 753},
        'signals': [match], 'completed_at': '2026-11-14T10:00:00+05:30',
        'analyzed_count': 499, 'error_count': 2, 'errors': [], 'run_status': 'partial'}
    algo.write_json(folder/'job.json', job)
    algo.write_json(folder/'result.json', result)
    algo.write_csv(folder/'universe_mapping.csv', list(instrument), [instrument])
    candles = [[f'2026-11-{day:02}', 100, 105, 95, 101, 1000] for day in range(1, 15)]
    algo.write_json(folder/'history/daily/AAA_123.json', {'source': 'Kite Connect',
        'symbol': 'AAA', 'instrument_token': 123, 'candles': candles})
    return service, folder, request, strategy, match, result


def minimal_child_report(symbol='AAA'):
    return {'symbol': symbol, 'period': {'through': '2026-11-14'}, 'trades': [
        {'symbol': symbol, 'signal_date': '2026-11-13', 'status': 'pending', 'signal_price': 100,
         'stop_loss': 95, 'target': 110}]}


def test_trade_log_uses_saved_parameters_candles_and_private_child_ownership(tmp_path):
    from backend.backtests import BacktestService
    service, folder, request, strategy, _, _ = saved_log_source(tmp_path)
    day = dt.date(2026, 11, 13)
    with patch('backend.high_probability.analyze', return_value=minimal_child_report()) as analyze, \
         patch('backend.high_probability.subprocess.Popen') as worker:
        first = service.stock_analysis(folder.name, 'AAA', day, 'alice')
        second = service.stock_analysis(folder.name, 'AAA', day, 'alice')
        assert first == second
        assert analyze.call_count == 1
        worker.assert_not_called()
    args = analyze.call_args.args
    assert len(args[0]) == 14
    assert args[2].strategy == strategy
    assert args[2].fee_bps == request.fee_bps and args[2].slippage_bps == request.slippage_bps
    assert args[3] == dt.date(2023, 11, 8)  # Balanced rolling-window extension.
    assert args[4] == dt.date(2026, 11, 14)
    children = BacktestService(None, tmp_path)
    identifier = first['job']['id']
    report = children.result(identifier, 'alice')
    assert report['source_context']['profile'] == 'balanced'
    assert report['source_context']['scan_settings'] == request.model_dump()
    assert report['source_context']['matched_signal_date'] == day.isoformat()
    assert report['source_context']['prior_statistics']['profit_factor'] == 2.5
    assert report['source_context']['signal_plan']['signal_price'] == 100
    assert report['source_context']['signal_plan']['stop_loss'] == 95
    assert report['source_context']['signal_plan']['target'] == 110
    child_folder = children.folder(identifier, 'alice')
    assert (child_folder/'trades.csv').exists()
    assert (child_folder/'history/daily/AAA_123.json').read_bytes() == (folder/'history/daily/AAA_123.json').read_bytes()
    assert children.trade_chart(identifier, day, user_id='alice')['symbol'] == 'AAA'
    for account in ['bob', None]:
        with pytest.raises(HTTPException) as exc:
            children.result(identifier, account)
        assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as exc:
        service.stock_analysis(folder.name, 'AAA', day, 'bob')
    assert exc.value.status_code == 404


def test_private_trade_log_rejects_symbols_and_dates_outside_the_saved_signal_list(tmp_path):
    service, folder, _, _, _, _ = saved_log_source(tmp_path)
    for symbol, day in [('BBB', dt.date(2026, 11, 13)), ('AAA', dt.date(2026, 11, 12))]:
        with pytest.raises(HTTPException) as exc:
            service.stock_analysis(folder.name, symbol, day, 'alice')
        assert exc.value.status_code == 404


def test_shared_snapshot_allows_only_its_signals_and_creates_different_private_reports(tmp_path):
    from backend.backtests import BacktestService
    service, folder, _, _, match, source = saved_log_source(tmp_path)
    public = {key: source[key] for key in ('settings', 'strategy', 'universe', 'completed_at',
        'analyzed_count', 'error_count', 'errors', 'run_status', 'signals')}
    public.update(through='2026-11-13', from_date='2026-11-13', checked_through='2026-11-14')
    snapshot = service._store_prescan_snapshot({**public, 'id': folder.name, 'owner_id': 'private-account'}, folder.name)
    assert 'source_id' not in snapshot and 'owner_id' not in snapshot and 'id' not in snapshot
    assert snapshot['snapshot_id'] != folder.name
    assert service._store_prescan_snapshot(public, folder.name) == snapshot
    day = dt.date(2026, 11, 13)
    with patch('backend.high_probability.analyze', side_effect=lambda *args, **kwargs: minimal_child_report()):
        alice = service.prescanned_stock_analysis(snapshot['snapshot_id'], 'AAA', day, 'alice')
        bob = service.prescanned_stock_analysis(snapshot['snapshot_id'], 'AAA', day, 'bob')
    assert alice['job']['id'] != bob['job']['id']
    children = BacktestService(None, tmp_path)
    assert children.result(bob['job']['id'], 'bob')['source_context']['kind'] == 'shared_prescan'
    with pytest.raises(HTTPException):
        children.result(bob['job']['id'], 'alice')
    for symbol, signal_day in [('BBB', day), ('AAA', dt.date(2026, 11, 12))]:
        with pytest.raises(HTTPException) as exc:
            service.prescanned_stock_analysis(snapshot['snapshot_id'], symbol, signal_day, 'bob')
        assert exc.value.status_code == 404
    # A later current-cache publication never changes what this snapshot means.
    algo.write_json(tmp_path/'data_cache/high_probability/prescanned.json', {'signals': []})
    with patch('backend.high_probability.analyze') as analyze:
        assert service.prescanned_stock_analysis(snapshot['snapshot_id'], 'AAA', day, 'bob') == bob
        analyze.assert_not_called()


def test_legacy_prescan_resolves_exact_saved_source_and_never_exposes_private_job_id(tmp_path):
    service, folder, _, _, _, source = saved_log_source(tmp_path)
    public = {key: source[key] for key in ('settings', 'strategy', 'universe', 'completed_at',
        'analyzed_count', 'error_count', 'errors', 'run_status', 'signals')}
    public.update(through='2026-11-13', checked_through='2026-11-14')
    cache = tmp_path/'data_cache/high_probability/prescanned.json'
    algo.write_json(cache, public)
    first = service._upgrade_prescan_snapshot(read_json(cache))
    second = service._upgrade_prescan_snapshot(read_json(cache))
    assert first['snapshot_id'] == second['snapshot_id']
    assert first['snapshot_id'] != folder.name
    assert 'source_id' not in first and 'owner_id' not in first
    unresolved = {**public, 'completed_at': 'another-run'}
    algo.write_json(cache, unresolved)
    assert 'snapshot_id' not in service._upgrade_prescan_snapshot(read_json(cache))


def test_trade_log_api_routes_apply_existing_account_authentication(tmp_path):
    auth = SimpleNamespace(status=Mock(return_value=SimpleNamespace(connected=True)), store=SimpleNamespace(path=tmp_path/'session'))
    app = create_app(auth)
    service, folder, _, _, _, source = saved_log_source(tmp_path, user_id=None)
    app.state.high_probability.root, app.state.high_probability.jobs = service.root, service.jobs
    route = f'/api/backtests/high-probability/{folder.name}/stocks/AAA/analysis?signal_date=2026-11-13'
    with TestClient(app, base_url='http://127.0.0.1:8000') as client:
        assert client.post(route, headers={'Origin': 'http://127.0.0.1:5173'}).status_code == 401
        sign_in_owner(client)
        with patch('backend.high_probability.analyze', return_value=minimal_child_report()):
            response = client.post(route)
        assert response.status_code == 200
        assert response.json()['job']['state'] == 'complete'
        assert client.post(route.replace('signal_date=2026-11-13', 'signal_date=invalid')).status_code == 422
        assert client.post(route.replace('signal_date=2026-11-13', 'signal_date=2026-11-12')).status_code == 404


def test_historical_log_rejects_regeneration_that_cannot_reproduce_selected_signal(tmp_path):
    service, folder, _, _, _, _ = saved_log_source(tmp_path)
    with patch('backend.high_probability.analyze', return_value={'trades': []}):
        with pytest.raises(HTTPException) as exc:
            service.stock_analysis(folder.name, 'AAA', dt.date(2026, 11, 13), 'alice')
    assert exc.value.status_code == 409
    assert not list((tmp_path/'data_cache/backtests/jobs').glob('*/job.json'))


def test_shared_log_rejects_source_result_replaced_after_snapshot(tmp_path):
    service, folder, _, _, _, source = saved_log_source(tmp_path)
    public = {key: source[key] for key in ('settings', 'strategy', 'universe', 'completed_at', 'signals')}
    public.update(through='2026-11-13', checked_through='2026-11-14')
    snapshot = service._store_prescan_snapshot(public, folder.name)
    source['completed_at'] = '2026-11-15T12:00:00+05:30'
    algo.write_json(folder/'result.json', source)
    with pytest.raises(HTTPException) as exc:
        service.prescanned_stock_analysis(snapshot['snapshot_id'], 'AAA', dt.date(2026, 11, 13), 'bob')
    assert exc.value.status_code == 409


def test_old_universe_prescan_is_not_fresh_for_expanded_selection(tmp_path):
    service = HighProbabilityService(None, tmp_path)
    algo.write_json(tmp_path/'data_cache/high_probability/prescanned.json', {
        'universe': {'index': 'Nifty 500', 'constituents': 500},
        'snapshot_id': 'a'*32, 'settings': HighProbabilityRequest().model_dump(),
        'checked_through': '2099-01-01', 'signals': []})
    assert service.prescanned()['state'] != 'ready'


@pytest.mark.parametrize(('first', 'expected'), [
    ('2021-11-08', 5), ('2022-11-08', 3), ('2024-11-08', 2),
    ('2025-11-08', 1), ('2026-05-01', None)])
def test_longest_covered_history_falls_back_per_stock(first, expected):
    history = signal_history({'first_eligible_session': first}, dt.date(2026, 11, 8), 5)
    assert history['history_years_used'] == expected
    assert history['history_fallback'] == (expected != 5)
    assert history['history_through'] == '2026-11-07'
    assert history['history_from'] >= first


def test_holding_average_and_win_rate_share_only_the_prior_closed_sample():
    data = report()
    data['period'] = {'first_eligible_session': '2021-11-01'}
    data['trades'][0].update(holding_sessions=4, holding_days=5)
    data['trades'][1].update(holding_sessions=10, holding_days=13)
    future = {**data['trades'][0], 'signal_date': '2026-11-07',
              'exit_date': '2026-11-09', 'holding_sessions': 100, 'holding_days': 140}
    data['trades'].append(future)
    row = matching_signals(data, HighProbabilityRequest(min_closed_trades=1), dt.date(2026, 11, 14))[0]
    assert row['closed_trades'] == 2 and row['win_rate_pct'] == 50
    assert row['average_holding_sessions'] == 7
    assert row['average_holding_days'] == 9
    assert row['history_years_used'] == 5


def candidate(symbol, win=80, count=10, factor=60, day='2026-11-10'):
    return {'symbol': symbol, 'signal_date': day, 'win_rate_pct': win,
            'closed_trades': count, 'profit_factor': factor}


def test_weekly_top_five_ranks_globally_and_is_deterministic_with_ties():
    candidates = [candidate(str(i), win=i+40) for i in range(9)]
    candidates += [candidate('Z', win=99, count=20), candidate('A', win=99, count=20),
                   candidate('B', win=99, count=21), candidate('C', win=99, count=21, factor=61)]
    result = select_weekly_signals(candidates)
    assert [row['symbol'] for row in result] == ['C', 'B', 'A', 'Z', '8']
    assert [row['weekly_rank'] for row in result] == [1, 2, 3, 4, 5]
    assert all(row['week_start'] == '2026-11-09' for row in result)
    assert select_weekly_signals(list(reversed(candidates))) == result


def test_week_boundaries_fewer_than_five_and_duplicate_signal_handling():
    rows = [candidate('A', day='2027-01-03'), candidate('B', day='2027-01-04')]
    result = select_weekly_signals(rows + [rows[0]])
    assert len(result) == 2
    assert {row['week_start'] for row in result} == {'2026-12-28', '2027-01-04'}
    assert all(row['weekly_rank'] == 1 for row in result)
    assert select_weekly_signals([]) == []


@pytest.mark.parametrize('policy', ['weekly_top5_win_rate_v1', SELECTION_POLICY])
def test_new_trade_logs_reproduce_extended_analysis_window_and_holding_context(tmp_path, policy):
    service, folder, _, _, match, source = saved_log_source(tmp_path, profile='original')
    match.update(average_holding_sessions=7.5, history_years_used=2, history_fallback=True)
    source.update(selection_policy=policy, analysis_from='2023-11-08', signals=[match])
    algo.write_json(folder/'result.json', source)
    with patch('backend.high_probability.analyze', return_value=minimal_child_report()) as analyze:
        child = service.stock_analysis(folder.name, 'AAA', dt.date(2026, 11, 13), 'alice')
    assert analyze.call_args.args[3] == dt.date(2023, 11, 8)
    context = read_json(tmp_path/'data_cache/backtests/jobs'/child['job']['id']/'result.json')['source_context']
    assert context['prior_statistics']['average_holding_sessions'] == 7.5
    assert context['prior_statistics']['history_years_used'] == 2


def test_unranked_five_year_prescan_cannot_be_reused_as_current_policy(tmp_path):
    service = HighProbabilityService(None, tmp_path)
    algo.write_json(tmp_path/'data_cache/high_probability/prescanned.json', {
        'universe': {'index': 'Nifty Total Market'}, 'snapshot_id': 'a'*32,
        'settings': HighProbabilityRequest().model_dump(), 'checked_through': '2099-01-01', 'signals': []})
    assert service.prescanned()['state'] != 'ready'


def test_worker_caps_the_combined_universe_after_all_stocks_are_analyzed(tmp_path, monkeypatch):
    now = algo.now_ist()
    store = SessionStore(tmp_path/'session')
    store.save(SavedSession('fakekey', 'faketoken', now, now + dt.timedelta(days=1)))
    monkeypatch.setenv('KITE_SESSION_PATH', str(store.path))
    service = HighProbabilityService(SimpleNamespace(
        status=Mock(return_value=SimpleNamespace(connected=True)), store=store), tmp_path)
    with patch('backend.high_probability.subprocess.Popen', return_value=SimpleNamespace(pid=os.getpid())):
        job = service.start(HighProbabilityRequest())
    folder = service.jobs/job['id']
    saved = read_json(folder/'job.json')
    saved['through'] = '2026-11-14'
    algo.write_json(folder/'job.json', saved)
    instruments = [{'symbol': f'S{i}', 'instrument_token': i+1, 'tick_size': .05} for i in range(8)]
    data = {'period': {'first_eligible_session': '2024-11-14', 'history_through': '2026-11-13'}}
    with patch('backend.high_probability_worker.algo.prepare_universe', return_value=(instruments, {'constituents': 8}, [])), \
         patch('backend.high_probability_worker.algo.fetch_history', return_value=([], None)), \
         patch('backend.high_probability_worker.analyze', return_value=data), \
         patch('backend.high_probability_worker.matching_signals', side_effect=[
             [candidate(f'S{i}', win=60+i)] for i in range(8)]):
        assert run(job['id'], root=tmp_path, client_factory=Mock(return_value=Mock())) == 0
    result = service.result(job['id'])
    assert result['candidate_count'] == 8 and result['qualified_count'] == 5
    assert result['analyzed_count'] == 8
    assert [row['symbol'] for row in result['signals']] == ['S7', 'S6', 'S5', 'S4', 'S3']
    assert result['analysis_from'] == '2021-11-08'
    assert result['selection_policy'] == SELECTION_POLICY
    assert service.status(job['id'])['qualified'] == 5



def test_weekly_defaults_allow_profitable_history_but_require_five_prior_trades():
    data = report()
    data['trades'] = [sample(50, '2026-11-01') for _ in range(3)] + [
        sample(-50, '2026-11-02') for _ in range(2)] + [data['trades'][-1]]
    rows = matching_signals(data, HighProbabilityRequest(), dt.date(2026, 11, 14))
    assert len(rows) == 1 and rows[0]['closed_trades'] == 5
    assert rows[0]['profit_factor'] == 1.5
    assert not matching_signals(data, HighProbabilityRequest(profit_factor_above=50), dt.date(2026, 11, 14))
    data['trades'].pop(0)
    assert not matching_signals(data, HighProbabilityRequest(), dt.date(2026, 11, 14))


def test_weekly_fetch_uses_only_fixed_defaults_and_requires_sign_in(tmp_path):
    auth = SimpleNamespace(status=Mock(return_value=SimpleNamespace(connected=True)), store=SimpleNamespace(path=tmp_path/'session'))
    app = create_app(auth)
    service = app.state.high_probability
    service.refresh_prescan = Mock()
    service.prescanned = Mock(return_value={'state': 'ready', 'report': {'signals': []}, 'job': None})
    route = '/api/backtests/high-probability/prescanned/refresh'
    with TestClient(app, base_url='http://127.0.0.1:8000') as client:
        assert client.post(route, headers={'Origin': 'http://127.0.0.1:5173'}).status_code == 401
        sign_in_owner(client)
        response = client.post(route)
        assert response.status_code == 200 and response.json()['state'] == 'ready'
        service.refresh_prescan.assert_called_once_with()
        assert client.post(route, json={'profit_factor_above': 0, 'years': 1}).status_code == 422
        service.refresh_prescan.assert_called_once_with()



def test_prior_win_rate_counts_net_break_even_and_keeps_money_metrics_unchanged():
    from backend.backtest import metrics
    data = report()
    priors = [sample(50, '2026-11-01') for _ in range(3)] + [
        sample(0, '2026-11-02') for _ in range(2)] + [sample(-50, '2026-11-03')]
    data['trades'] = priors + [data['trades'][-1]]
    row = matching_signals(data, HighProbabilityRequest(), dt.date(2026, 11, 14))[0]
    assert row['win_rate_pct'] == pytest.approx(100*5/6)
    assert row['profitable_win_rate_pct'] == 50
    assert row['win_rate_basis'] == 'profit_or_net_breakeven'
    assert (row['profitable_trades'], row['breakeven_trades'], row['losing_trades']) == (3, 2, 1)
    assert row['profit_factor'] == 3
    assert metrics(priors)['win_rate_pct'] == 50  # General report accounting retains its definition.
    assert row['average_holding_sessions'] == metrics(priors)['average_holding_sessions']


def test_breakeven_stop_with_cost_loss_is_not_a_net_breakeven_win():
    data = report()
    priors = [sample(100, '2026-11-01') for _ in range(3)] + [
        {**sample(-1, '2026-11-02'), 'exit_reason': 'breakeven_stop'} for _ in range(2)]
    data['trades'] = priors + [data['trades'][-1]]
    row = matching_signals(data, HighProbabilityRequest(), dt.date(2026, 11, 14))[0]
    assert row['win_rate_pct'] == 60
    assert row['breakeven_trades'] == 0 and row['losing_trades'] == 2


def test_break_even_outcome_after_the_signal_cannot_improve_its_prior_score():
    data = report()
    priors = [sample(100, '2026-11-01') for _ in range(3)] + [sample(-1, '2026-11-02') for _ in range(2)]
    future = {**sample(0, '2026-11-09'), 'signal_date': '2026-11-07'}
    data['trades'] = priors + [future, data['trades'][-1]]
    row = matching_signals(data, HighProbabilityRequest(), dt.date(2026, 11, 14))[0]
    assert row['closed_trades'] == 5 and row['win_rate_pct'] == 60
    assert row['breakeven_trades'] == 0


def test_old_win_rate_basis_cannot_satisfy_current_weekly_cache(tmp_path):
    service = HighProbabilityService(None, tmp_path)
    algo.write_json(tmp_path/'data_cache/high_probability/prescanned.json', {
        'universe': {'index': 'Nifty Total Market'}, 'snapshot_id': 'a'*32,
        'selection_policy': 'weekly_top5_win_rate_v1', 'settings': HighProbabilityRequest().model_dump(),
        'checked_through': '2099-01-01', 'signals': []})
    assert service.prescanned()['state'] != 'ready'


@pytest.mark.parametrize('be,shift', [(False,False),(False,True),(True,False),(True,True)])
def test_weekly_management_changes_only_the_two_switches(be, shift):
    management = WeeklyManagement(breakeven_at_half_target=be, target_shift_after_first_target=shift)
    request = management.scan_request()
    assert request.strategy['breakeven_at_half_target'] is be
    assert request.strategy['target_shift_after_first_target'] is shift
    assert request.model_dump(exclude={'strategy'}) == HighProbabilityRequest().model_dump(exclude={'strategy'})
    assert (request.profit_factor_above,request.min_closed_trades,request.reward_risk)==(1,5,2)


def test_all_management_combinations_publish_separate_lists_on_read(tmp_path):
    service = HighProbabilityService(None,tmp_path)
    paths=set()
    for index,(be,shift) in enumerate([(False,False),(False,True),(True,False),(True,True)]):
        management=WeeklyManagement(breakeven_at_half_target=be,target_shift_after_first_target=shift)
        settings=management.scan_request().model_dump()
        folder=service.jobs/(str(index+1)*32)
        symbol=f'CASE{index}'
        algo.write_json(folder/'job.json',{'id':folder.name,'state':'complete','request':settings,'through':'2026-11-15','shared_prescan':True})
        algo.write_json(folder/'result.json',{'settings':settings,'strategy':settings['strategy'],
            'selection_policy':SELECTION_POLICY,'management_rule_version':BREAKEVEN_RULE_VERSION,
            'universe':{'index':'Nifty Total Market','constituents':753},'latest_trading_day':'2026-11-13',
            'signals':[{'symbol':symbol,'signal_date':'2026-11-13'}]})
        with patch('backend.high_probability.latest_weekday_cutoff',return_value=dt.date(2026,11,13)),patch.object(service,'start') as start:
            result=service.prescanned(management)
        assert result['state']=='ready' and result['report']['signals'][0]['symbol']==symbol
        assert result['report']['settings']['strategy']==settings['strategy']
        start.assert_not_called()
        paths.add(service.prescan_cache_path(management))
    assert len(paths)==4
    for index,(be,shift) in enumerate([(False,False),(False,True),(True,False),(True,True)]):
        management=WeeklyManagement(breakeven_at_half_target=be,target_shift_after_first_target=shift)
        with patch('backend.high_probability.latest_weekday_cutoff',return_value=dt.date(2026,11,13)):
            assert service.prescanned(management)['report']['signals'][0]['symbol']==f'CASE{index}'


def test_mismatched_management_report_is_hidden_until_correct_variant_is_ready(tmp_path):
    service=HighProbabilityService(None,tmp_path)
    management=WeeklyManagement(breakeven_at_half_target=False,target_shift_after_first_target=False)
    algo.write_json(service.prescan_cache_path(management), {'settings':HighProbabilityRequest().model_dump(),
        'snapshot_id':'a'*32,'signals':[{'symbol':'WRONG'}]})
    assert service.prescanned(management)['report'] is None


def test_weekly_fetch_api_accepts_only_boolean_management_switches(tmp_path):
    auth=SimpleNamespace(status=Mock(return_value=SimpleNamespace(connected=True)),store=SimpleNamespace(path=tmp_path/'session'))
    app=create_app(auth);service=app.state.high_probability
    service.refresh_prescan=Mock();service.prescanned=Mock(return_value={'state':'waiting','report':None,'job':None})
    path='/api/backtests/high-probability/prescanned'
    flags={'breakeven_at_half_target':False,'target_shift_after_first_target':True}
    with TestClient(app,base_url='http://127.0.0.1:8000') as client:
        sign_in_owner(client)
        assert client.post(path+'/refresh',json=flags).status_code==200
        assert service.refresh_prescan.call_args.args[0].model_dump()==flags
        assert client.get(path,params=flags).status_code==200
        assert service.prescanned.call_args.args[0].model_dump()==flags
        assert client.post(path+'/refresh',json={**flags,'win_rate_above':99}).status_code==422
        assert client.post(path+'/refresh',json={'breakeven_at_half_target':'false'}).status_code==422

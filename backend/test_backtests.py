from backend.test_support import sign_in_owner
"""Offline execution, causality, accounting, API and single-instrument tests."""

import dataclasses
import datetime as dt
import json
import os
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
import pytest

import breakout_algo as algo
from backend.backtest import (BacktestRequest, all_signals, analysis_dates, analyze,
                              history_start, metrics, simulate_trade, warmup_bars)
from backend.backtests import BacktestService
from backend.backtest_worker import run
from backend.main import SavedSession, SessionStore, create_app
from trade_management import halfway_trigger, managed_bar


DAY = dt.date(2025, 1, 1)
INSTRUMENT = {"symbol": "AAA", "company_name": "Alpha", "instrument_token": "1",
              "tick_size": "0.05", "kite_symbol": "AAA", "series": "EQ"}
CFG = {"reference_lookback": 20, "swing_bars": 1, "min_touch_gap": 2,
       "atr_period": 3, "comparison_period": 3, "max_slope_atr": 0}


def bar(i, o=100, h=104, l=96, c=101, v=100, base=DAY):
    return algo.Candle(base + dt.timedelta(days=i), o, h, l, c, v)


def signal(i=0):
    return {"Stock name": "AAA", "signal_date": str(DAY + dt.timedelta(days=i)),
            "scenario": "6.1 resistance breakout", "Entry price": "100", "Stop loss": "95",
            "Target price": "110", "risk_reward": 2, "instrument_token": "1"}


def fixture_bars(base=DAY):
    bars = [bar(i, 97, 99, 96, 97.2, base=base) for i in range(24)]
    rows = [(97.8, 100, 96.5, 98), (97.2, 98.5, 96, 97), (97.8, 100, 96, 98),
            (97.8, 98.5, 96.5, 98), (98.5, 99.5, 97, 98.6),
            (98.6, 99.4, 97.4, 98.7), (98.7, 99.5, 97.5, 98.8), (98.8, 103, 98.5, 102.8)]
    bars.extend(bar(24 + i, *row, v=300 if i == 7 else 100, base=base) for i, row in enumerate(rows))
    return bars


@pytest.mark.parametrize("years", [1, 2, 3, 5])
def test_calendar_periods_cutoff_and_leap_day(years):
    start, end = analysis_dates(years, dt.datetime(2024, 2, 29, 16, tzinfo=algo.IST))
    assert end == dt.date(2024, 2, 29)
    assert start == dt.date(2024 - years, 2, 28)
    assert analysis_dates(years, dt.datetime(2024, 3, 1, 10, tzinfo=algo.IST))[1] == end


@pytest.mark.parametrize("bad", [
    {"years": 0}, {"years": 4}, {"symbols": ["AAA", "BBB"]}, {"symbol": "../AAA"},
    {"quantity": 0}, {"quantity": 1.1}, {"fee_bps": float("nan")},
    {"slippage_bps": -1}, {"strategy": {"atr_period": 1.5}},
    {"strategy": {"atr_period": True}}, {"strategy": {"trend_anchors": 100}},
    {"strategy": {"unexpected": "private"}}, {"strategy": {"stop_mode": "unknown"}},
    {"strategy": {"breakout_body_fraction": 2}},
])
def test_invalid_requests_rejected(bad):
    with pytest.raises(ValueError):
        BacktestRequest.model_validate({"symbol": "AAA", **bad})


def test_next_session_open_entry_costs_and_risk():
    request = BacktestRequest(symbol="AAA", quantity=10, fee_bps=10, slippage_bps=10)
    bars = [bar(0), bar(1, o=101), bar(2, o=102, h=111, l=100, c=110)]
    trade, entry_index, exit_index = simulate_trade(bars, 0, signal(), request, .05)
    assert (entry_index, exit_index) == (1, 2)
    assert trade["entry_price"] == pytest.approx(101.15)
    assert trade["exit_price"] == pytest.approx(109.85)
    assert trade["risk_amount"] == pytest.approx(61.5)
    assert trade["net_pnl"] == pytest.approx(87 - 2.11)
    assert trade["planned_reward_risk"] == pytest.approx(8.85 / 6.15)
    assert trade["net_r"] == pytest.approx(84.89 / 61.5)


@pytest.mark.parametrize("entry,target,tick,expected", [
    (100, 110, .05, 105), (100, 90, .05, 95),
])
def test_halfway_trigger_rounds_in_favorable_direction(entry, target, tick, expected):
    assert halfway_trigger(entry, target, tick) == expected


def test_halfway_trigger_is_inclusive_and_directional_for_short_positions():
    at_trigger = algo.Candle(DAY, 100, 100, 95, 96, 100)
    below_trigger = algo.Candle(DAY, 100, 100, 95.05, 95.05, 100)
    result = managed_bar(at_trigger, 100, 105, 90, 95)
    untouched = managed_bar(below_trigger, 100, 105, 90, 95)
    assert result["breakeven_activated"] and result["effective_stop_loss"] == 100
    assert not untouched["breakeven_activated"]


def test_backtest_break_even_activation_persists_into_later_bars():
    bars = [bar(0), bar(1, o=100, h=104, l=99, c=100),
            bar(2, o=100, h=105, l=100.5, c=104),
            bar(3, o=103, h=104, l=100, c=102)]
    trade, _, _ = simulate_trade(bars, 0, signal(), BacktestRequest(symbol="AAA"), .05)
    assert trade["breakeven_activated"]
    assert trade["breakeven_activated_date"] == str(DAY + dt.timedelta(days=2))
    assert trade["effective_stop_loss"] == 100
    assert trade["exit_price"] == 100 and trade["exit_reason"] == "breakeven_stop"


def test_target_shift_is_independent_and_persists_to_extension():
    first = algo.Candle(DAY, 108, 109, 108, 108.5, 100)
    second = algo.Candle(DAY + dt.timedelta(days=1), 109, 111, 108, 110, 100)
    shifted = managed_bar(first, 100, 95, 107.5, None, extension_target=110)
    closed = managed_bar(second, 100, 95, 107.5, None, extension_target=110,
                         target_shift_armed=True)
    assert shifted["target_shift_activated_now"] and shifted["effective_target"] == 110
    assert not shifted["breakeven_activated"]
    assert closed["exit_price"] == 110 and closed["exit_reason"] == "extended_target"


def test_historical_target_shift_uses_two_r_fallback_when_no_resistance_is_given():
    setup = {**signal(), "Target price": "107.50", "risk_reward": 1.5}
    bars = [bar(0), bar(1, o=100, h=104, l=96, c=101),
            bar(2, o=108, h=109, l=108, c=108.5),
            bar(3, o=109, h=111, l=108, c=110)]
    trade, _, _ = simulate_trade(
        bars, 0, setup,
        BacktestRequest(symbol="AAA", strategy={"breakeven_at_half_target": False,
                                                   "target_shift_after_first_target": True}), .05)
    assert trade["extension_target"] == 110
    assert trade["target_shift_activated"] and trade["target_shift_activated_date"] == str(DAY + dt.timedelta(days=2))
    assert trade["exit_price"] == 110 and trade["exit_reason"] == "extended_target"


@pytest.mark.parametrize("policy,price,reason", [("stop_first", 95, "ambiguous_stop"),
                                                ("target_first", 110, "ambiguous_target")])
def test_intraday_ambiguity_is_explicit(policy, price, reason):
    trade, _, _ = simulate_trade([bar(0), bar(1, h=112, l=94)], 0, signal(),
                                 BacktestRequest(symbol="AAA", same_bar_policy=policy), .05)
    assert trade["ambiguous"] and trade["exit_price"] == price and trade["exit_reason"] == reason


@pytest.mark.parametrize("opening,price,reason", [(90, 90, "stop_gap"), (115, 110, "target_gap")])
def test_opening_gaps_resolve_before_intraday_ambiguity(opening, price, reason):
    trade, _, _ = simulate_trade([bar(0), bar(1), bar(2, o=opening, h=120, l=85)],
                                 0, signal(), BacktestRequest(symbol="AAA"), .05)
    assert trade["exit_price"] == price and trade["exit_reason"] == reason
    assert not trade["ambiguous"]


@pytest.mark.parametrize("opening", [94, 95, 110, 115])
def test_invalid_next_open_skips_entry(opening):
    trade, _, _ = simulate_trade([bar(0), bar(1, o=opening)], 0, signal(), BacktestRequest(symbol="AAA"), .05)
    assert trade["status"] == "skipped" and trade["net_pnl"] is None


def test_signal_day_prices_cannot_exit_trade_and_zero_volume_cannot_fill():
    bars = [bar(0, h=200, l=1), bar(1, h=200, l=1, v=0), bar(2)]
    trade, entry, _ = simulate_trade(bars, 0, signal(), BacktestRequest(symbol="AAA"), .05)
    assert entry == 2 and trade["status"] == "open"
    assert trade["unrealized_gross_pnl"] == 1
    pending, _, _ = simulate_trade(bars[:1], 0, signal(), BacktestRequest(symbol="AAA"), .05)
    summary = metrics([trade, pending])
    assert summary["closed_trades"] == 0 and summary["net_pnl"] == 0
    assert summary["win_rate_pct"] is None and summary["profit_factor"] is None
    assert summary["pending_signals"] == 1


def test_metrics_profit_factor_payoff_and_exit_order_drawdown():
    request = BacktestRequest(symbol="AAA")
    win, _, _ = simulate_trade([bar(0), bar(1, h=111)], 0, signal(), request, .05)
    lose, _, _ = simulate_trade([bar(0), bar(1, l=94)], 0, signal(), request, .05)
    win["exit_date"], lose["exit_date"] = "2025-01-02", "2025-01-03"
    summary = metrics([lose, win])
    assert summary["net_pnl"] == 5
    assert summary["profit_factor"] == 2 and summary["payoff_ratio"] == 2
    assert summary["win_loss_count_ratio"] == 1 and summary["win_rate_pct"] == 50
    assert summary["maximum_realized_drawdown"] == 5 and summary["expectancy_net_r"] == .5
    assert metrics([win])["profit_factor"] is None


def test_causal_signals_unchanged_when_later_prices_change():
    bars = fixture_bars()
    cfg = algo.StrategyConfig(**CFG)
    original = all_signals(bars, INSTRUMENT, cfg, DAY, bars[-1].date)
    assert original and original[-1][0] == 31
    future = bars + [bar(32, o=1000, h=2000, l=1, c=1500, v=1_000_000)]
    with patch("breakout_algo.observed_outcome", side_effect=AssertionError("future outcome read")):
        extended = all_signals(future, INSTRUMENT, cfg, DAY, bars[-1].date)
    assert original == extended
    result = analyze(future, INSTRUMENT, BacktestRequest(symbol="AAA", strategy=CFG), DAY, bars[-1].date)
    assert result["summary"]["pending_signals"] == 1
    assert result["period"]["history_through"] == str(bars[-1].date)


def test_every_historical_signal_and_overlap_policy():
    bars = [bar(i) for i in range(8)]
    signals = [(0, signal(0)), (2, signal(2))]
    for mode, entered, skipped in [("independent_signals", 2, 0), ("one_position", 1, 1)]:
        with patch("backend.backtest.all_signals", return_value=signals):
            result = analyze(bars, INSTRUMENT, BacktestRequest(symbol="AAA", position_mode=mode), DAY, bars[-1].date)
        assert len(result["trades"]) == 2
        assert result["summary"]["entered_trades"] == entered
        assert result["summary"]["skipped_signals"] == skipped
        if mode == "one_position":
            assert result["trades"][1]["net_pnl"] is None and result["trades"][1]["entry_date"] is None
        else:
            assert result["trades"][1]["overlaps_prior_trade"]


def test_history_warmup_does_not_shorten_requested_period():
    cfg = algo.StrategyConfig()
    assert warmup_bars(cfg) > cfg.reference_lookback
    assert history_start(DAY, cfg) < DAY - dt.timedelta(days=300)


@pytest.fixture
def setup(tmp_path):
    auth = SimpleNamespace(status=Mock(return_value=SimpleNamespace(connected=True)),
                           store=SimpleNamespace(path=tmp_path / "session.json"))
    service = BacktestService(auth, tmp_path)
    run_dir = tmp_path / "results/scan_fixture"
    algo.write_json(run_dir / "run.json", {"status": "complete", "completed_at": "2026-11-10T10:00:00+05:30"})
    algo.write_csv(run_dir / "signals_audit.csv", ["Stock name"], [{"Stock name": "AAA"}])
    algo.write_csv(run_dir / "universe_mapping.csv", list(INSTRUMENT),
                   [INSTRUMENT, {**INSTRUMENT, "symbol": "BBB", "instrument_token": "2"}])
    app = create_app(auth)
    app.state.backtests.root, app.state.backtests.jobs = service.root, service.jobs
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        sign_in_owner(client)
        yield client, service, auth


def test_api_options_only_shortlisted_stocks_and_period_choices(setup):
    client, _, _ = setup
    data = client.get("/api/backtests/options").json()
    assert data["stocks"] == [{"symbol": "AAA", "company_name": "Alpha"}]
    assert data["years"] == [1, 2, 3, 5] and data["default_years"] == 2


def test_manual_stock_selection_can_use_mapped_nifty500_members_outside_shortlist(setup):
    client, service, _ = setup
    algo.write_json(service.root / "data_cache/universe_metadata.json", {"index": "Nifty Total Market"})
    algo.write_csv(service.root / "data_cache/universe_mapping.csv", list(INSTRUMENT),
                   [INSTRUMENT, {**INSTRUMENT, "symbol": "BBB", "instrument_token": "2"}])
    assert {item["symbol"] for item in client.get("/api/backtests/options").json()["stocks"]} == {"AAA", "BBB"}
    with patch("backend.backtests.subprocess.Popen", return_value=SimpleNamespace(pid=os.getpid())):
        response = client.post("/api/backtests", json={"symbol": "BBB", "years": 5})
    assert response.status_code == 202 and response.json()["job"]["symbol"] == "BBB"
    assert client.post("/api/backtests", json={"symbol": "UNKNOWN"}).status_code == 422


def test_api_start_validates_and_attaches_duplicate_job(setup):
    client, service, _ = setup
    with patch("backend.backtests.subprocess.Popen", return_value=SimpleNamespace(pid=os.getpid())) as spawn:
        first = client.post("/api/backtests", json={"symbol": " aaa ", "years": 3})
        second = client.post("/api/backtests", json={"symbol": "AAA", "years": 3})
        assert first.status_code == second.status_code == 202
        identifier = first.json()["job"]["id"]
        assert second.json()["job"]["id"] == identifier and spawn.call_count == 1
        assert client.post("/api/backtests", json={"symbol": "AAA", "years": 1}).status_code == 409
        assert client.post("/api/backtests", json={"symbol": "BBB"}).status_code == 422
        args, kwargs = spawn.call_args
        assert args[0][-2:] == ["backend.backtest_worker", identifier]
        assert kwargs["start_new_session"] and kwargs["env"]["KITE_SESSION_PATH"] == str(service.auth.store.path)
    assert client.get(f"/api/backtests/{identifier}/result").status_code == 409
    assert client.get("/api/backtests/not-a-job").status_code == 404
    assert client.get("/api/backtests").json()["jobs"][0]["symbol"] == "AAA"


def test_api_auth_origin_and_secret_free_validation(setup):
    client, _, auth = setup
    with patch("backend.backtests.subprocess.Popen") as spawn:
        response = client.post("/api/backtests", json={"symbol": "AAA"}, headers={"Origin": "https://other.example"})
        assert response.status_code == 403
        response = client.post("/api/backtests", json={"symbol": "AAA", "strategy": {"secret": "do-not-echo"}})
        assert response.status_code == 422 and "do-not-echo" not in response.text
        auth.status.return_value = SimpleNamespace(connected=False, state="expired")
        assert client.post("/api/backtests", json={"symbol": "AAA"}).status_code == 401
        spawn.assert_not_called()


def test_restart_recovers_job_and_detects_dead_worker(setup):
    client, service, _ = setup
    with patch("backend.backtests.subprocess.Popen", return_value=SimpleNamespace(pid=os.getpid())):
        identifier = client.post("/api/backtests", json={"symbol": "AAA"}).json()["job"]["id"]
    restarted = BacktestService(service.auth, service.root)
    assert restarted.status(identifier)["state"] == "queued"
    path = service.folder(identifier) / "job.json"
    job = json.loads(path.read_text())
    job["started_at"] = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)).isoformat()
    algo.write_json(path, job)
    with patch("backend.backtests.os.kill", side_effect=ProcessLookupError):
        assert restarted.status(identifier)["state"] == "failed"


def test_worker_downloads_only_one_instrument_and_exports_real_analysis(setup, monkeypatch):
    client, service, _ = setup
    now = algo.now_ist()
    SessionStore(service.auth.store.path).save(SavedSession("fakeapikey", "privateaccesstoken", now, now + dt.timedelta(days=1)))
    monkeypatch.setenv("KITE_SESSION_PATH", str(service.auth.store.path))
    with patch("backend.backtests.subprocess.Popen", return_value=SimpleNamespace(pid=os.getpid())):
        identifier = client.post("/api/backtests", json={"symbol": "AAA", "years": 3, "strategy": CFG}).json()["job"]["id"]
    through = dt.date.fromisoformat(json.loads((service.folder(identifier) / "job.json").read_text())["through"])
    bars = fixture_bars(base=through - dt.timedelta(days=31))
    sdk = Mock()

    def history(token, from_date, to_date, interval, **kwargs):
        lower, upper = dt.date.fromisoformat(from_date[:10]), dt.date.fromisoformat(to_date[:10])
        return [{**dataclasses.asdict(b), "date": dt.datetime.combine(b.date, dt.time(), tzinfo=algo.IST)}
                for b in bars if lower <= b.date <= upper]

    sdk.historical_data.side_effect = history
    factory = Mock(return_value=sdk)
    with patch("backend.scan_worker.time.sleep"):
        assert run(identifier, root=service.root, client_factory=factory) == 0
    assert sdk.historical_data.call_count >= 3
    assert {call.args[0] for call in sdk.historical_data.call_args_list} == {1}
    sdk.instruments.assert_not_called()
    sdk.quote.assert_not_called()
    assert not (service.root / "data_cache/daily").exists()
    assert client.get(f"/api/backtests/{identifier}").json()["job"]["state"] == "complete"
    response = client.get(f"/api/backtests/{identifier}/result")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert "privateaccesstoken" not in response.text and "fakeapikey" not in response.text
    result = response.json()
    assert result["symbol"] == "AAA" and result["period"]["years"] == 3
    assert result["summary"]["signals"] == 1 and result["trades"][0]["status"] == "pending"
    csv = client.get(f"/api/backtests/{identifier}/trades.csv")
    assert csv.status_code == 200 and "net_pnl" in csv.text.splitlines()[0]
    assert len(csv.text.splitlines()) == 2
    chart = client.get(f"/api/backtests/{identifier}/trades/{result['trades'][0]['signal_date']}/chart")
    assert chart.status_code == 200
    assert chart.json()["symbol"] == "AAA"
    assert chart.json()["candles"][-1]["date"] == result["trades"][0]["signal_date"]
    assert chart.json()["levels"]["entry_price"] is None


def test_worker_failure_is_sanitized_and_not_success_with_empty_data(setup, monkeypatch):
    client, service, _ = setup
    now = algo.now_ist()
    SessionStore(service.auth.store.path).save(SavedSession("fakeapikey", "privateaccesstoken", now, now + dt.timedelta(days=1)))
    monkeypatch.setenv("KITE_SESSION_PATH", str(service.auth.store.path))
    with patch("backend.backtests.subprocess.Popen", return_value=SimpleNamespace(pid=os.getpid())):
        identifier = client.post("/api/backtests", json={"symbol": "AAA"}).json()["job"]["id"]
    sdk = Mock()
    sdk.historical_data.side_effect = RuntimeError("privateaccesstoken fakeapikey broker internals")
    assert run(identifier, root=service.root, client_factory=Mock(return_value=sdk)) == 1
    response = client.get(f"/api/backtests/{identifier}")
    assert response.json()["job"]["state"] == "failed"
    assert "privateaccesstoken" not in response.text and "broker internals" not in response.text
    assert client.get(f"/api/backtests/{identifier}/result").status_code == 409


@pytest.fixture
def chart_setup(setup):
    client, service, _ = setup
    identifier = "a" * 32
    folder = service.jobs / identifier
    trade = {"signal_date": str(DAY + dt.timedelta(days=20)), "entry_date": str(DAY + dt.timedelta(days=21)),
             "exit_date": str(DAY + dt.timedelta(days=30)), "signal_price": 101,
             "entry_price": 102, "exit_price": 105, "stop_loss": 95, "target": 110}
    algo.write_json(folder / "job.json", {"id": identifier, "state": "complete", "instrument": INSTRUMENT})
    algo.write_json(folder / "result.json", {"symbol": "AAA", "period": {"through": str(DAY + dt.timedelta(days=40))}, "trades": [trade]})
    path = folder / "history/daily/AAA_1.json"
    algo.write_json(path, {"symbol": "AAA", "instrument_token": 1, "private": "must-not-escape",
                          "candles": [[str(DAY + dt.timedelta(days=i)), 100, 104, 96, 101, 1000] for i in range(55)]})
    return client, path, f"/api/backtests/{identifier}/trades/{trade['signal_date']}/chart"


def test_chart_uses_saved_trade_window_and_never_later_than_analysis_end(chart_setup):
    client, _, url = chart_setup
    with patch("backend.scan_worker.KiteConnect") as broker:
        response = client.get(url + "?before=10&after=20")
        broker.assert_not_called()
    assert response.status_code == 200
    data = response.json()
    assert data["candles"][0]["date"] == str(DAY + dt.timedelta(days=10))
    assert data["candles"][-1]["date"] == str(DAY + dt.timedelta(days=40))
    assert len(data["candles"]) == 31
    assert data["levels"]["entry_price"] == 102 and data["levels"]["exit_price"] == 105
    assert "must-not-escape" not in response.text
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("query", ["before=-1", "before=121", "after=61"])
def test_chart_context_bounds_are_validated(chart_setup, query):
    client, _, url = chart_setup
    assert client.get(url + "?" + query).status_code == 422


def test_unknown_trade_and_mismatched_cache_do_not_return_another_chart(chart_setup):
    client, path, url = chart_setup
    assert client.get(url.replace("2025-01-21", "2025-01-22")).status_code == 404
    cache = json.loads(path.read_text())
    cache["symbol"] = "BBB"
    algo.write_json(path, cache)
    assert client.get(url).status_code == 409


def test_missing_or_malformed_saved_chart_explains_how_to_recover(chart_setup):
    client, path, url = chart_setup
    cached = json.loads(path.read_text())
    cached["candles"][0][2] = 1
    algo.write_json(path, cached)
    assert client.get(url).status_code == 409
    path.unlink()
    response = client.get(url)
    assert response.status_code == 409
    assert "Run a new historical analysis" in response.json()["detail"]


def test_break_even_arms_before_a_same_bar_target_extension_and_reversal():
    candle = algo.Candle(DAY, 100, 112, 99, 105, 100)
    result = managed_bar(candle, 100, 95, 110, 105, extension_target=116)
    assert result['breakeven_activated'] and result['target_shift_activated']
    assert result['effective_stop_loss'] == 100 and result['effective_target'] == 116
    assert result['exit_price'] == 110 and result['exit_reason'] == 'original_target_return'
    assert not result['ambiguous']  # Both admissible paths now protect the original target.


def test_independent_recent_reports_are_not_crowded_out_by_weekly_links(tmp_path):
    from backend.backtests import BacktestService
    from types import SimpleNamespace
    service = BacktestService(SimpleNamespace(), tmp_path)
    owner = service.owner_key('alice')
    for index in range(25):
        identifier = f'{index:032x}'
        folder = service.jobs / identifier
        folder.mkdir(parents=True)
        data = {'id': identifier, 'state': 'complete', 'symbol': 'AAA', 'years': 5, 'owner_id': owner}
        if index:
            data['source_context'] = {'kind': 'shared_prescan'}
        algo.write_json(folder / 'job.json', data)
    rows = service.recent('alice')
    assert len(rows) == 1 and rows[0]['id'] == f'{0:032x}'
    assert rows[0]['report_origin'] == 'independent'
    assert service.recent('bob') == []
    assert service.status(f'{1:032x}', 'alice')['report_origin'] == 'weekly_scan'

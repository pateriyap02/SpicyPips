from backend.test_support import sign_in_owner
import dataclasses
import datetime as dt
import json
import os
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
import pytest

import breakout_algo as algo
from backend.main import SavedSession, SessionStore, create_app
from backend.screenings import ScreeningRequest, qualifies, matched
from backend.screening_worker import run


@pytest.mark.parametrize("win,factor,count,coverage,expected", [
    (80, 3, 10, True, True), (75, 3, 10, True, False), (80, 2, 10, True, False),
    (None, 3, 0, True, False), (100, None, 10, True, False), (80, 3, 10, False, False),
    (80, 3, 0, True, False),
])
def test_thresholds_are_strict_and_require_defined_metrics_and_coverage(win, factor, count, coverage, expected):
    assert qualifies({"win_rate_pct": win, "profit_factor": factor, "closed_trades": count}, coverage, 1) is expected


def test_matching_modes_never_mix_thresholds_between_periods():
    row = {"periods": {"1": {"passes": True}, "5": {"passes": False}}}
    assert matched(row, [1, 5], "any")
    assert not matched(row, [1, 5], "all")
    assert not qualifies({"win_rate_pct": 80, "profit_factor": 3, "closed_trades": 9}, True, 10)


@pytest.mark.parametrize("payload", [{"periods": []}, {"periods": [4]}, {"periods": [1, 1]},
                                      {"min_closed_trades": 0}, {"match_mode": "unknown"}])
def test_invalid_screen_settings_are_rejected(payload):
    with pytest.raises(ValueError):
        ScreeningRequest.model_validate(payload)


def test_nifty500_parser_keeps_official_additional_constituents_and_rejects_wrong_universes():
    csv = "Company Name,Symbol,Series\n" + "\n".join(f"Company {i},S{i:03},EQ" for i in range(753))
    assert len(algo.parse_universe(csv)) == 753
    with pytest.raises(algo.AlgoError):
        algo.parse_universe("\n".join(csv.splitlines()[:251]))
    assert algo.UNIVERSE_URL.endswith("ind_niftytotalmarket_list.csv")


@pytest.fixture
def setup(tmp_path):
    auth = SimpleNamespace(status=Mock(return_value=SimpleNamespace(connected=True)),
                           store=SimpleNamespace(path=tmp_path / "session.json"))
    app = create_app(auth)
    for name, directory in [("screenings", "screenings"), ("backtests", "backtests")]:
        service = getattr(app.state, name)
        service.root, service.jobs = tmp_path, tmp_path / f"data_cache/{directory}/jobs"
    app.state.terminal.root, app.state.terminal.jobs = tmp_path, tmp_path / "data_cache/terminal/jobs"
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        sign_in_owner(client)
        yield client, app, auth


def test_api_starts_only_on_request_deduplicates_and_protects_other_market_jobs(setup):
    client, app, _ = setup
    with patch("backend.screenings.subprocess.Popen", return_value=SimpleNamespace(pid=os.getpid())) as spawn:
        options = client.get("/api/screenings/options").json()
        assert options["periods"] == [1, 2, 3, 5]
        assert options["strategy_defaults"]["breakeven_at_half_target"] is True
        assert options["strategy_defaults"]["target_shift_after_first_target"] is False
        assert client.get("/api/screenings").json() == {"jobs": []}
        spawn.assert_not_called()
        first = client.post("/api/screenings", json={"periods": [1, 5]})
        assert first.status_code == 202
        identifier = first.json()["job"]["id"]
        assert client.post("/api/screenings", json={"periods": [1, 5]}).json()["job"]["id"] == identifier
        assert spawn.call_count == 1
        assert client.post("/api/screenings", json={"periods": [5]}).status_code == 409
        assert client.post("/api/terminal/refresh").status_code == 409
        assert client.get(f"/api/screenings/{identifier}/result").status_code == 409
    args, kwargs = spawn.call_args
    assert args[0][-2:] == ["backend.screening_worker", identifier]
    assert kwargs["start_new_session"]
    assert kwargs["env"]["KITE_SESSION_PATH"] == str(app.state.auth.store.path)


def test_auth_origin_and_validation_are_sanitized(setup):
    client, _, auth = setup
    with patch("backend.screenings.subprocess.Popen") as spawn:
        assert client.post("/api/screenings", json={}, headers={"Origin": "https://outside.example"}).status_code == 403
        response = client.post("/api/screenings", json={"strategy": {"secret": "do-not-echo"}})
        assert response.status_code == 422 and "do-not-echo" not in response.text
        auth.status.return_value = SimpleNamespace(connected=False, state="expired")
        assert client.post("/api/screenings", json={}).status_code == 401
        spawn.assert_not_called()


def test_worker_downloads_once_per_stock_reuses_signals_and_opens_reports_without_kite(setup, monkeypatch):
    client, app, auth = setup
    root = app.state.screenings.root
    now = algo.now_ist()
    SessionStore(auth.store.path).save(SavedSession("fakeapikey", "privateaccesstoken", now, now + dt.timedelta(days=1)))
    monkeypatch.setenv("KITE_SESSION_PATH", str(auth.store.path))
    with patch("backend.screenings.subprocess.Popen", return_value=SimpleNamespace(pid=os.getpid())):
        identifier = client.post("/api/screenings", json={"periods": [1, 2, 3, 5], "fee_bps": 10}).json()["job"]["id"]
    instruments = [{"symbol": symbol, "company_name": symbol + " Company", "instrument_token": token,
                    "tick_size": .05, "kite_symbol": symbol, "series": "EQ"} for symbol, token in [("AAA", 1), ("BBB", 2)]]
    sdk = Mock()
    def historical(token, lower, upper, interval, **kwargs):
        start, end = dt.date.fromisoformat(lower[:10]), dt.date.fromisoformat(upper[:10])
        return [{"date": dt.datetime.combine(start + dt.timedelta(days=i), dt.time(), tzinfo=algo.IST),
                 "open": 100, "high": 103, "low": 99, "close": 101, "volume": 1000}
                for i in range((end - start).days + 1)]
    sdk.historical_data.side_effect = historical
    with patch("backend.screening_worker.algo.prepare_universe", return_value=(instruments, {"index": "Nifty 500", "constituents": 2}, [])), \
         patch("backend.screening_worker.all_signals", wraps=algo_all_signals()) as signals, \
         patch("backend.scan_worker.time.sleep"):
        assert run(identifier, root=root, client_factory=Mock(return_value=sdk)) == 0
        assert signals.call_count == 2
    result = client.get(f"/api/screenings/{identifier}/result").json()
    assert result["analyzed_count"] == 2 and result["qualified_count"] == 0
    assert result["error_count"] == 0 and result["run_status"] == "complete"
    assert all(set(row["periods"]) == {"1", "2", "3", "5"} for row in result["stocks"])
    assert all(item["coverage_ok"] for row in result["stocks"] for item in row["periods"].values())
    assert len(list((root / f"data_cache/screenings/jobs/{identifier}/history/daily").glob("*.json"))) == 2
    with patch("backend.screening_worker.KiteConnect") as factory:
        response = client.post(f"/api/screenings/{identifier}/stocks/AAA/analysis?years=5")
        assert response.status_code == 200
        child_id = response.json()["job"]["id"]
        assert client.post(f"/api/screenings/{identifier}/stocks/AAA/analysis?years=5").json()["job"]["id"] == child_id
        factory.assert_not_called()
    child = client.get(f"/api/backtests/{child_id}/result")
    assert child.status_code == 200
    assert child.json()["symbol"] == "AAA" and child.json()["period"]["years"] == 5
    assert child.json()["settings"]["execution"]["fee_bps"] == 10
    assert "privateaccesstoken" not in child.text
    assert client.post(f"/api/screenings/{identifier}/stocks/UNKNOWN/analysis?years=5").status_code == 404


def algo_all_signals():
    from backend.backtest import all_signals
    return all_signals


def test_expanded_universe_rejects_an_old_500_stock_csv():
    old = 'Company Name,Symbol,Series\n' + '\n'.join(f'Company {i},S{i:03},EQ' for i in range(500))
    with pytest.raises(algo.AlgoError):
        algo.parse_universe(old)
    expanded = 'Company Name,Symbol,Series\n' + '\n'.join(f'Company {i},S{i:03},EQ' for i in range(750))
    assert len(algo.parse_universe(expanded)) == 750
    assert algo.UNIVERSE_NAME == 'Nifty Total Market'

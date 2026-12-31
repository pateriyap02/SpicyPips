"""Paced, detached Nifty Total Market historical-performance worker."""

import datetime as dt
import os
from pathlib import Path
import re
import signal
import sys
from types import SimpleNamespace

from kiteconnect import KiteConnect

import breakout_algo as algo
from backend.backtest import BacktestRequest, all_signals, analysis_dates, analyze, history_start
from backend.main import SessionStore, DEFAULT_SESSION_PATH
from backend.scan_worker import SDKMarketClient
from backend.screenings import ScreeningRequest, qualifies, matched
from backend.terminal import ROOT, read_json
from trade_management import MANAGEMENT_RULE_VERSION


def run(identifier, root=ROOT, client_factory=KiteConnect):
    if not re.fullmatch(r"[a-f0-9]{32}", identifier):
        return 1
    folder = root / "data_cache/screenings/jobs" / identifier
    job = read_json(folder / "job.json")
    if not job:
        return 1
    result = None
    try:
        request = ScreeningRequest.model_validate(job["request"])
        cfg = algo.StrategyConfig(**request.strategy)
        end = dt.date.fromisoformat(job["through"])
        anchor = dt.datetime.combine(end, dt.time(16), tzinfo=algo.IST)
        earliest, _ = analysis_dates(max(request.periods), anchor)
        session = SessionStore(Path(os.environ.get("KITE_SESSION_PATH", str(DEFAULT_SESSION_PATH)))).load()
        if session is None or session.expires_at <= algo.now_ist():
            raise algo.LoginRequired("Reconnect to Kite.")
        sdk = client_factory(api_key=session.api_key, timeout=20)
        sdk.set_access_token(session.access_token)
        client = SDKMarketClient(sdk)
        job.update(state="running", phase="preparing", message="Loading official Nifty Total Market constituents and instrument mapping.")
        algo.write_json(folder / "job.json", job)
        universe_args = SimpleNamespace(cache_dir=root / "data_cache", universe_file=None,
                                        refresh=False, allow_partial=True)
        instruments, metadata, missing = algo.prepare_universe(client, universe_args)
        columns = ["symbol", "company_name", "series", "kite_symbol", "isin", "instrument_token", "tick_size"]
        algo.write_csv(folder / "universe_mapping.csv", columns, instruments)
        result = {"id": identifier, "universe": metadata, "periods": request.periods,
                  "management_rule_version": MANAGEMENT_RULE_VERSION,
                  "match_mode": request.match_mode, "through": end.isoformat(),
                  "thresholds": {"win_rate_above": 75, "profit_factor_above": 2,
                                 "min_closed_trades": request.min_closed_trades},
                  "execution": request.model_dump(exclude={"periods", "match_mode", "min_closed_trades", "strategy"}),
                  "strategy": vars(cfg), "stocks": [], "errors": [
                      {"symbol": item["symbol"], "reason": "No exact NSE cash instrument mapping."} for item in missing],
                  "notes": ["Both thresholds are strict and use net closed-trade results after configured costs.",
                      ("Break-even stop moves to entry at halfway to the first target." if cfg.breakeven_at_half_target else "Break-even stop adjustment is off."),
                      ("At 80% of the original entry-to-target distance, extend to the next resistance or 2R and enable a separate original-target return exit; the stop remains below entry or at break-even. Once reached, a return to the original target closes the trade; gaps fill at the open." if cfg.target_shift_after_first_target else "Target extension is off."),
                      "A period needs enough indicator warm-up at its start and recent data at its end (within seven calendar days).",
                      "Undefined win rates or profit factors, including no-loss samples, do not qualify.",
                      "Current Nifty Total Market membership and Kite prices as supplied are used for all historical periods.",
                      "A high historical win rate with few trades does not establish future performance; closed-trade counts are shown."]}
        job.update(total=metadata["constituents"], completed=len(missing), phase="analyzing")
        settings = request.model_dump(exclude={"periods", "match_mode", "min_closed_trades"})
        history_args = SimpleNamespace(cache_dir=folder / "history", refresh=False)
        for instrument in instruments:
            symbol = instrument["symbol"]
            job.update(last_symbol=symbol, message=f"Downloading and evaluating {symbol} across the selected periods.")
            algo.write_json(folder / "job.json", job)
            try:
                bars, _ = algo.fetch_history(client, instrument, history_start(earliest, cfg), end, history_args)
                signals = all_signals(bars, instrument, cfg, earliest, end)
                row = {"symbol": symbol, "company_name": instrument.get("company_name", ""),
                       "isin": instrument.get("isin", ""), "periods": {}}
                for years in request.periods:
                    start, _ = analysis_dates(years, anchor)
                    report = analyze(bars, instrument, BacktestRequest(symbol=symbol, years=years, **settings),
                                     start, end, signals=signals)
                    coverage = report["period"]
                    first, last = coverage["first_eligible_session"], coverage["history_through"]
                    coverage_ok = bool(first and last and dt.date.fromisoformat(first) <= start + dt.timedelta(days=7)
                                       and dt.date.fromisoformat(last) >= end - dt.timedelta(days=7))
                    row["periods"][str(years)] = {"summary": report["summary"], "coverage_ok": coverage_ok,
                        "first_eligible_session": first, "history_through": last,
                        "passes": qualifies(report["summary"], coverage_ok, request.min_closed_trades)}
                row["qualified"] = matched(row, request.periods, request.match_mode)
                row["matching_periods"] = [year for year in request.periods if row["periods"][str(year)]["passes"]]
                result["stocks"].append(row)
                job["qualified"] += int(row["qualified"])
            except algo.LoginRequired:
                raise
            except algo.KiteError as exc:
                if exc.status in {401, 403}:
                    raise
                result["errors"].append({"symbol": symbol, "reason": "Kite could not provide this stock's history."})
            except Exception:
                result["errors"].append({"symbol": symbol, "reason": "This stock's history could not be analyzed."})
            job["completed"] += 1
            algo.write_json(folder / "job.json", job)
        if not result["stocks"]:
            raise algo.AlgoError("No stock history could be analyzed.")
        result.update(run_status="partial" if result["errors"] else "complete", completed_at=algo.now_ist().isoformat(),
                      analyzed_count=len(result["stocks"]), qualified_count=job["qualified"], error_count=len(result["errors"]))
        job.update(state="complete", phase="complete", message="Performance screen complete." if not result["errors"] else
                   "Performance screen finished with incomplete coverage. Review the missing stocks.")
    except algo.LoginRequired:
        job.update(state="failed", phase="failed", message="The Kite session expired. Reconnect before running the performance screen.")
    except algo.KiteError as exc:
        job.update(state="failed", phase="failed", message="Check Kite historical-data access and reconnect before retrying the screen.")
    except KeyboardInterrupt:
        job.update(state="failed", phase="failed", message="The performance screen was interrupted. Start a new screen to retry.")
    except Exception:
        job.update(state="failed", phase="failed", message="The performance screen could not finish. Check Kite connectivity and data access.")
    finally:
        if result is not None:
            algo.write_json(folder / "result.json", result)
        job["finished_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
        algo.write_json(folder / "job.json", job)
    return 0 if job["state"] == "complete" else 1


if __name__ == "__main__":
    def interrupted(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupted)
    sys.exit(run(sys.argv[1]))

"""Paced Nifty Total Market recent-signal worker with prior-outcome statistics."""

import datetime as dt
import os
from pathlib import Path
import re
import shutil
import signal
import sys
from types import SimpleNamespace

from kiteconnect import KiteConnect

import breakout_algo as algo
from backend.backtest import BacktestRequest, analysis_dates, analyze, history_start
from backend.main import SessionStore, DEFAULT_SESSION_PATH
from backend.scan_worker import SDKMarketClient
from trade_management import BREAKEVEN_RULE_VERSION
from backend.high_probability import HighProbabilityRequest, matching_signals, select_weekly_signals, SELECTION_POLICY, WEEKLY_LIMIT, WIN_RATE_BASIS
from backend.terminal import ROOT, read_json


def run(identifier, root=ROOT, client_factory=KiteConnect):
    if not re.fullmatch(r"[a-f0-9]{32}", identifier):
        return 1
    folder = root / "data_cache/high_probability/jobs" / identifier
    job = read_json(folder / "job.json")
    if not job:
        return 1
    result = None
    try:
        request = HighProbabilityRequest.model_validate(job["request"])
        cfg = algo.StrategyConfig(**{**request.strategy, "reward_risk": request.reward_risk})
        end = dt.date.fromisoformat(job["through"])
        anchor = dt.datetime.combine(end, dt.time(16), tzinfo=algo.IST)
        earliest, _ = analysis_dates(request.years, anchor)
        earliest -= dt.timedelta(days=request.days - 1)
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
        result = {"id": identifier, "universe": metadata, "through": end.isoformat(),
                  "from": (end - dt.timedelta(days=request.days - 1)).isoformat(),
                  "settings": request.model_dump(), "strategy": vars(cfg), "signals": [], "latest_trading_day": None,
                  "selection_policy": SELECTION_POLICY, "management_rule_version": BREAKEVEN_RULE_VERSION, "win_rate_basis": WIN_RATE_BASIS, "weekly_limit": WEEKLY_LIMIT, "analysis_from": earliest.isoformat(),
                  "errors": [{"symbol": item["symbol"], "reason": "No exact NSE cash instrument mapping."} for item in missing]}
        job.update(total=metadata["constituents"], completed=len(missing), phase="analyzing")
        settings = request.model_dump(include={"quantity", "fee_bps", "slippage_bps", "position_mode", "same_bar_policy"})
        settings["strategy"] = vars(cfg)
        analyzed_count = 0
        history_args = SimpleNamespace(cache_dir=folder / "history", refresh=False)
        # Management switches change exits, not the historical price download.
        # Reuse completed scans' same-day source prices; fetch_history still validates
        # the exact requested dates and instrument before accepting the copied cache.
        sources = sorted((root / "data_cache/high_probability/jobs").glob("*/job.json"),
                         key=lambda path: path.stat().st_mtime, reverse=True)
        source_folders = [path.parent for path in sources if read_json(path, {}).get("state") == "complete"]
        for instrument in instruments:
            symbol = instrument["symbol"]
            job.update(last_symbol=symbol, message=f"Downloading and evaluating {symbol} for recent signals and prior historical performance.")
            algo.write_json(folder / "job.json", job)
            try:
                name = f"{symbol}_{instrument['instrument_token']}.json"
                destination = history_args.cache_dir / "daily" / name
                if not destination.exists():
                    for source_folder in source_folders:
                        source = source_folder / "history/daily" / name
                        if source.is_file():
                            cached = read_json(source, {})
                            if (cached.get("fetched_on") == algo.now_ist().date().isoformat()
                                    and cached.get("from") == history_start(earliest, cfg).isoformat()
                                    and cached.get("to") == end.isoformat()):
                                destination.parent.mkdir(parents=True, exist_ok=True)
                                shutil.copyfile(source, destination)
                                break
                bars, _ = algo.fetch_history(client, instrument, history_start(earliest, cfg), end, history_args)
                report = analyze(bars, instrument, BacktestRequest(symbol=symbol, years=request.years, **settings), earliest, end)
                coverage = report["period"]
                first, last = coverage["first_eligible_session"], coverage["history_through"]
                if last and (result["latest_trading_day"] is None or last > result["latest_trading_day"]):
                    result["latest_trading_day"] = last
                if not (first and last and dt.date.fromisoformat(first) < end
                        and dt.date.fromisoformat(last) >= end - dt.timedelta(days=7)):
                    result["errors"].append({"symbol": symbol, "reason": "Incomplete historical coverage."})
                else:
                    matches = matching_signals(report, request, end)
                    result["signals"].extend({**row, "company_name": instrument.get("company_name", "")} for row in matches)
                    job["qualified"] += len(matches)
                    analyzed_count += 1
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
        if not analyzed_count:
            raise algo.AlgoError("No stock history could be analyzed.")
        result["candidate_count"] = len(result["signals"])
        result["signals"] = select_weekly_signals(result["signals"])
        job["qualified"] = len(result["signals"])
        result.update(run_status="partial" if result["errors"] else "complete", completed_at=algo.now_ist().isoformat(),
                      analyzed_count=analyzed_count, qualified_count=job["qualified"], error_count=len(result["errors"]))
        job.update(state="complete", phase="complete", message="High probability scan complete." if not result["errors"] else
                   "High probability scan finished with incomplete coverage. Review the missing stocks.")
    except algo.LoginRequired:
        job.update(state="failed", phase="failed", message="The Kite session expired. Reconnect before running the high probability scan.")
    except algo.KiteError as exc:
        job.update(state="failed", phase="failed", message="Check Kite historical-data access and reconnect before retrying the screen.")
    except KeyboardInterrupt:
        job.update(state="failed", phase="failed", message="The high probability scan was interrupted. Start a new screen to retry.")
    except Exception:
        job.update(state="failed", phase="failed", message="The high probability scan could not finish. Check Kite connectivity and data access.")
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

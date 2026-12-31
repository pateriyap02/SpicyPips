"""Download only the chosen instrument and persist its historical analysis."""

import datetime as dt
import os
from pathlib import Path
import re
import signal
import sys
from types import SimpleNamespace

from kiteconnect import KiteConnect

import breakout_algo as algo
from backend.backtest import BacktestRequest, analyze, history_start
from backend.backtests import CSV_COLUMNS
from backend.main import SessionStore, DEFAULT_SESSION_PATH
from backend.scan_worker import SDKMarketClient
from backend.terminal import ROOT, read_json


def run(identifier, root=ROOT, client_factory=KiteConnect):
    if not re.fullmatch(r"[a-f0-9]{32}", identifier):
        return 1
    folder = root / "data_cache/backtests/jobs" / identifier
    job = read_json(folder / "job.json")
    if not job:
        return 1
    try:
        request = BacktestRequest.model_validate(job["request"])
        cfg = algo.StrategyConfig(**request.strategy)
        start, end = dt.date.fromisoformat(job["from"]), dt.date.fromisoformat(job["through"])
        session = SessionStore(Path(os.environ.get("KITE_SESSION_PATH", str(DEFAULT_SESSION_PATH)))).load()
        if session is None or session.expires_at <= algo.now_ist():
            raise algo.LoginRequired("Reconnect to Kite.")
        sdk = client_factory(api_key=session.api_key, timeout=20)
        sdk.set_access_token(session.access_token)
        job.update(state="running", phase="downloading", message="Downloading only the chosen stock's daily candles and indicator warm-up.")
        algo.write_json(folder / "job.json", job)
        args = SimpleNamespace(cache_dir=folder / "history", refresh=True)
        # Separate cache: never truncate/overwrite the terminal scanner's data.
        bars, _ = algo.fetch_history(SDKMarketClient(sdk), job["instrument"], history_start(start, cfg), end, args)
        job.update(phase="analyzing", message="Evaluating all historical signals and hypothetical trade outcomes.")
        algo.write_json(folder / "job.json", job)
        result = analyze(bars, job["instrument"], request, start, end)
        result.update(id=identifier, data_source="Kite Connect daily historical API",
                      completed_at=algo.now_ist().isoformat())
        algo.write_json(folder / "result.json", result)
        algo.write_csv(folder / "trades.csv", CSV_COLUMNS, result["trades"])
        job.update(state="complete", phase="complete", message="Historical trades and performance statistics are ready.")
    except algo.LoginRequired:
        job.update(state="failed", phase="failed", message="The Kite session expired. Reconnect and start the analysis again.")
    except algo.KiteError as exc:
        job.update(state="failed", phase="failed", message=(
            "Historical-data access is not enabled for this Kite app." if exc.status == 403 else
            "Kite could not return the selected stock's history. Check connectivity and try again."))
    except KeyboardInterrupt:
        job.update(state="failed", phase="failed", message="Historical analysis was interrupted. Start a new analysis to retry.")
    except Exception:
        # Broker exceptions can include credentials; never persist or expose them.
        job.update(state="failed", phase="failed", message="Historical analysis could not finish. Check Kite data access and try again.")
    finally:
        job["finished_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
        algo.write_json(folder / "job.json", job)
    return 0 if job["state"] == "complete" else 1


if __name__ == "__main__":
    def interrupted(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupted)
    sys.exit(run(sys.argv[1]))

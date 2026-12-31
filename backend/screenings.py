"""Historical performance screening across the official Nifty Total Market universe."""

import datetime as dt
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Literal
import uuid

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, field_validator

import breakout_algo as algo
from backend.backtest import AnalysisSettings, BacktestRequest, analysis_dates, analyze
from backend.backtests import BacktestService, CSV_COLUMNS, MARKET_START_LOCK, has_active_job
from backend.terminal import ROOT, read_csv, read_json
from trade_management import MANAGEMENT_RULE_VERSION, LEGACY_MANAGEMENT_RULE_VERSION


class ScreeningRequest(AnalysisSettings):
    periods: list[Literal[1, 2, 3, 5]] = Field(default_factory=lambda: [1, 2, 3, 5], min_length=1, max_length=4)
    match_mode: Literal["all", "any"] = "all"
    min_closed_trades: int = Field(default=1, ge=1, le=10000, strict=True)

    @field_validator("periods")
    @classmethod
    def unique_periods(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Choose each period once.")
        return sorted(value)


def qualifies(summary, coverage_ok, minimum):
    win, factor = summary.get("win_rate_pct"), summary.get("profit_factor")
    return bool(coverage_ok and summary.get("closed_trades", 0) >= minimum
                and win is not None and factor is not None and win > 75 and factor > 2)


def matched(row, periods, mode):
    checks = [row.get("periods", {}).get(str(year), {}).get("passes", False) for year in periods]
    return all(checks) if mode == "all" else any(checks)


class ScreeningService(BacktestService):
    def __init__(self, auth, root=ROOT):
        super().__init__(auth, root)
        self.jobs = root / "data_cache/screenings/jobs"

    def start(self, request):
        status = self.auth.status()
        if not status.connected:
            raise HTTPException(503 if status.state == "unavailable" else 401, "Connect to Kite before screening historical performance.")
        _, end = analysis_dates(max(request.periods))
        payload = request.model_dump()
        with MARKET_START_LOCK, self.lock:
            for path in self.jobs.glob("*/job.json"):
                current = self.status(path.parent.name)
                if current["state"] in {"queued", "running"}:
                    existing = read_json(path, {})
                    if existing.get("request") == payload and existing.get("through") == end.isoformat() and existing.get("configured_universe") == algo.UNIVERSE_NAME:
                        return current
                    raise HTTPException(409, "Another universe screen is running. Wait for it to finish.")
            if has_active_job(self.root, ["backtests", "terminal", "high_probability"]):
                raise HTTPException(409, "A market scan or stock analysis is running. Wait for it to finish before screening the universe.")
            identifier = uuid.uuid4().hex
            folder = self.jobs / identifier
            folder.mkdir(parents=True)
            job = {"id": identifier, "state": "queued", "phase": "preparing", "request": payload,
                   "management_rule_version": MANAGEMENT_RULE_VERSION,
                   "configured_universe": algo.UNIVERSE_NAME, "periods": request.periods, "through": end.isoformat(), "total": 750,
                   "completed": 0, "qualified": 0, "last_symbol": None,
                   "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                   "message": "Preparing the official Nifty Total Market universe and its historical performance screen."}
            algo.write_json(folder / "job.json", job)
            environment = os.environ.copy()
            environment["KITE_SESSION_PATH"] = str(self.auth.store.path)
            try:
                with (folder / "worker.log").open("w") as log:
                    process = subprocess.Popen([sys.executable, "-m", "backend.screening_worker", identifier],
                        cwd=self.root, env=environment, stdin=subprocess.DEVNULL,
                        stdout=log, stderr=log, start_new_session=True)
                algo.atomic_text(folder / "worker.pid", str(process.pid))
            except OSError:
                job.update(state="failed", phase="failed", message="Could not start the performance screen. Try again.")
                algo.write_json(folder / "job.json", job)
                raise HTTPException(500, job["message"]) from None
            return self.status(identifier)

    def stock_analysis(self, identifier, symbol, years):
        result = self.result(identifier)
        row = next((item for item in result["stocks"] if item["symbol"] == symbol), None)
        if row is None or str(years) not in row.get("periods", {}):
            raise HTTPException(404, "This stock and period are not available in the selected screen.")
        folder = self.folder(identifier)
        instrument = next((item for item in read_csv(folder / "universe_mapping.csv") if item["symbol"] == symbol), None)
        if instrument is None:
            raise HTTPException(409, "Saved stock history is unavailable. Run a new screen.")
        request = ScreeningRequest.model_validate(read_json(folder / "job.json")["request"])
        analysis = BacktestRequest(symbol=symbol, years=years,
                                  **request.model_dump(exclude={"periods", "match_mode", "min_closed_trades"}))
        end = dt.date.fromisoformat(result["through"])
        start, _ = analysis_dates(years, dt.datetime.combine(end, dt.time(16), tzinfo=algo.IST))
        cache_name = f"{symbol}_{instrument['instrument_token']}.json"
        source = folder / "history/daily" / cache_name
        cached = read_json(source)
        if not cached:
            raise HTTPException(409, "Saved stock history is unavailable. Run a new screen.")
        child_id = uuid.uuid5(uuid.NAMESPACE_URL, f"myalgo:{identifier}:{symbol}:{years}").hex
        target = self.root / "data_cache/backtests/jobs" / child_id
        with self.lock:
            if read_json(target / "job.json", {}).get("state") != "complete":
                bars = algo.candles_from_rows(cached["candles"], dt.date.min, end)
                report = analyze(bars, instrument, analysis, start, end,
                                 management_rule_version=result.get("management_rule_version") or LEGACY_MANAGEMENT_RULE_VERSION)
                report.update(id=child_id, data_source=f"Saved Kite history from {result.get('universe', {}).get('index', 'saved universe')} performance screen",
                              completed_at=algo.now_ist().isoformat())
                (target / "history/daily").mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target / "history/daily" / cache_name)
                algo.write_json(target / "result.json", report)
                algo.write_csv(target / "trades.csv", CSV_COLUMNS, report["trades"])
                algo.write_json(target / "job.json", {"id": child_id, "symbol": symbol, "years": years,
                    "state": "complete", "phase": "complete", "from": start.isoformat(), "through": end.isoformat(),
                    "request": analysis.model_dump(), "instrument": instrument,
                    "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "message": "Trade report created from the screen's saved history; no new Kite download."})
        return {"job": BacktestService(self.auth, self.root).status(child_id)}


def install_screenings(app):
    service = ScreeningService(app.state.auth)
    app.state.screenings = service
    router = APIRouter(prefix="/api/screenings")

    @router.get("/options")
    def options():
        return {"periods": [1, 2, 3, 5], "defaults": ScreeningRequest().model_dump(),
                "strategy_defaults": vars(algo.StrategyConfig()),
                "universe": "Nifty Total Market", "win_rate_above": 75, "profit_factor_above": 2}

    @router.get("")
    def recent():
        return {"jobs": service.recent()}

    @router.post("", status_code=202)
    def start(request: ScreeningRequest):
        return {"job": service.start(request)}

    @router.get("/{identifier}")
    def status(identifier: str):
        return {"job": service.status(identifier)}

    @router.get("/{identifier}/result")
    def result(identifier: str):
        return service.result(identifier)

    @router.post("/{identifier}/stocks/{symbol}/analysis")
    def stock_analysis(identifier: str, symbol: str, years: int = Query(default=2)):
        if years not in {1, 2, 3, 5}:
            raise HTTPException(422, "Choose a period of 1, 2, 3, or 5 years.")
        return service.stock_analysis(identifier, symbol, years)

    app.include_router(router)

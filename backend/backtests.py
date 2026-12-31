"""Single-stock historical analysis API with persistent background jobs."""

from __future__ import annotations

import datetime as dt
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import uuid

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse

import breakout_algo as algo
from backend.backtest import BacktestRequest, analysis_dates
from backend.terminal import ROOT, TerminalService, read_csv, read_json
from trade_management import MANAGEMENT_RULE_VERSION


CSV_COLUMNS = ["symbol", "signal_date", "scenario", "signal_price", "stop_loss", "target",
    "status", "skip_reason", "quantity", "entry_date", "entry_price", "exit_date", "exit_price",
    "exit_reason", "ambiguous", "overlaps_prior_trade", "signal_reward_risk", "planned_reward_risk",
    "risk_amount", "gross_pnl", "fees", "net_pnl", "realized_r", "net_r", "return_pct",
    "holding_sessions", "holding_days", "mark_date", "mark_price", "unrealized_gross_pnl",
    "effective_target", "extension_target", "target_shift_enabled", "target_shift_activated", "original_target_stop_activated", "original_target_exit_activated",
    "target_shift_activated_date", "target_shift_activation_at_open", "target_shift_trigger_price",
    "initial_stop_loss", "effective_stop_loss", "breakeven_enabled", "breakeven_trigger_price",
    "breakeven_activated", "breakeven_activated_date", "breakeven_activation_at_open", "management_rule_version"]

MARKET_START_LOCK = threading.RLock()


def has_active_job(root, kinds):
    for kind in kinds:
        for path in (root / f"data_cache/{kind}/jobs").glob("*/job.json"):
            job = read_json(path, {})
            if job.get("state") not in {"queued", "running"}:
                continue
            try:
                os.kill(int((path.parent / "worker.pid").read_text()), 0)
                return True
            except PermissionError:
                return True
            except (OSError, ValueError):
                try:
                    if (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(job["started_at"])).total_seconds() < 15:
                        return True
                except (KeyError, ValueError):
                    pass
    return False


class BacktestService:
    def __init__(self, auth, root: Path = ROOT):
        self.auth, self.root = auth, root
        self.jobs = root / "data_cache/backtests/jobs"
        self.lock = threading.Lock()

    def shortlist(self):
        terminal = TerminalService(self.auth, self.root)
        run, _ = terminal.latest_run()
        symbols = {row["Stock name"] for row in read_csv(run / "signals_audit.csv")} if run else set()
        members = {member["symbol"]: member for member in terminal.mapping(run) if member["symbol"] in symbols}
        screens = []
        for path in (self.root / "data_cache/screenings/jobs").glob("*/job.json"):
            job = read_json(path, {})
            if job.get("state") == "complete":
                screens.append((job.get("finished_at", ""), path.parent))
        if screens:
            _, directory = max(screens)
            selected = {row["symbol"] for row in read_json(directory / "result.json", {}).get("stocks", []) if row.get("qualified")}
            members.update({member["symbol"]: member for member in read_csv(directory / "universe_mapping.csv") if member["symbol"] in selected})
        return sorted(members.values(), key=lambda member: member["symbol"])

    @staticmethod
    def owner_key(user_id):
        return hashlib.sha256(str(user_id).encode()).hexdigest() if user_id else None

    @staticmethod
    def folder_owners(folder, job=None):
        owners = read_json(folder / "owners.json")
        if isinstance(owners, dict) and isinstance(owners.get("owners"), list):
            return set(owners["owners"])
        job = job if job is not None else read_json(folder / "job.json", {})
        return {job.get("owner_id")}

    def folder(self, identifier, user_id=None):
        if not re.fullmatch(r"[a-f0-9]{32}", identifier):
            raise HTTPException(404, "Historical analysis not found.")
        folder = self.jobs / identifier
        if not (folder / "job.json").is_file() or self.owner_key(user_id) not in self.folder_owners(folder):
            raise HTTPException(404, "Historical analysis not found.")
        return folder

    def available_stocks(self):
        members = {row["symbol"]: row for row in self.shortlist()}
        metadata = read_json(self.root / "data_cache/universe_metadata.json", {})
        if metadata.get("index") == "Nifty Total Market":
            members = {row["symbol"]: row for row in read_csv(self.root / "data_cache/universe_mapping.csv")}
        return sorted(members.values(), key=lambda row: row["symbol"])

    def status(self, identifier, user_id=None):
        folder = self.folder(identifier, user_id)
        job = read_json(folder / "job.json", {})
        if job.get("state") in {"queued", "running"}:
            try:
                os.kill(int((folder / "worker.pid").read_text()), 0)
            except PermissionError:
                pass
            except (OSError, ValueError):
                started = dt.datetime.fromisoformat(job["started_at"])
                if (dt.datetime.now(dt.timezone.utc) - started).total_seconds() > 15:
                    # Re-read before changing state: the worker may have finished
                    # between the initial read and the process liveness check.
                    job = read_json(folder / "job.json", {})
                    if job.get("state") in {"queued", "running"}:
                        job.update(state="failed", message="The analysis was interrupted. Start a new analysis to retry.",
                                   finished_at=dt.datetime.now(dt.timezone.utc).isoformat())
                        algo.write_json(folder / "job.json", job)
        return {**{key: job.get(key) for key in (
            "id", "symbol", "years", "state", "phase", "from", "through", "started_at", "finished_at", "message",
            "periods", "total", "completed", "qualified", "last_symbol")},
            "report_origin": "weekly_scan" if job.get("source_context") else "independent"}

    def recent(self, user_id=None):
        owner = self.owner_key(user_id)
        paths = sorted(self.jobs.glob("*/job.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        recent = []
        for path in paths:
            job = read_json(path, {})
            # Linked weekly reports remain addressable by ID, but must not
            # replace the user's independently selected analysis on restoration.
            if job.get('source_context') or owner not in self.folder_owners(path.parent, job):
                continue
            recent.append(self.status(path.parent.name, user_id))
            if len(recent) == 20:
                break
        return recent

    def transfer_user_jobs(self, old_user_id, new_user_id):
        old_owner, new_owner = self.owner_key(old_user_id), self.owner_key(new_user_id)
        if old_owner is None or new_owner is None or old_owner == new_owner:
            return 0
        moved = 0
        with MARKET_START_LOCK, self.lock:
            for path in self.jobs.glob("*/job.json"):
                folder = path.parent
                owners = self.folder_owners(folder, read_json(path, {}))
                if old_owner not in owners:
                    continue
                owners.add(new_owner)
                algo.write_json(folder / "owners.json", {"owners": sorted(owners)})
                moved += 1
        return moved

    def start(self, request: BacktestRequest, user_id=None):
        status = self.auth.status()
        if not status.connected:
            raise HTTPException(503 if status.state == "unavailable" else 401,
                                "Connect to Kite before starting historical analysis.")
        instrument = next((m for m in self.available_stocks() if m["symbol"] == request.symbol), None)
        if instrument is None:
            raise HTTPException(422, "Choose a stock from the available Nifty Total Market universe or shortlist.")
        start, end = analysis_dates(request.years)
        payload = request.model_dump()
        with MARKET_START_LOCK, self.lock:
            if has_active_job(self.root, ["screenings", "terminal", "high_probability"]):
                raise HTTPException(409, "A shared market scan is running. Wait for it to finish before starting a stock analysis.")
            owner = self.owner_key(user_id)
            for path in self.jobs.glob("*/job.json"):
                existing = read_json(path, {})
                if existing.get("state") in {"queued", "running"}:
                    if owner not in self.folder_owners(path.parent, existing):
                        raise HTTPException(409, "Another account's historical analysis is running. Wait for it to finish before starting a new one.")
                    current = self.status(path.parent.name, user_id)
                    if (existing.get("request") == payload and existing.get("through") == end.isoformat()
                            and existing.get("instrument") == instrument):
                        return current
                    raise HTTPException(409, "Another historical analysis is running. Wait for it to finish before starting a different one.")
            identifier = uuid.uuid4().hex
            folder = self.jobs / identifier
            folder.mkdir(parents=True)
            job = {"id": identifier, "symbol": request.symbol, "years": request.years,
                   "management_rule_version": MANAGEMENT_RULE_VERSION,
                   "state": "queued", "phase": "preparing", "request": payload,
                   "instrument": instrument, "from": start.isoformat(), "through": end.isoformat(),
                   "started_at": dt.datetime.now(dt.timezone.utc).isoformat(), "finished_at": None,
                   "message": "Preparing historical analysis for the selected stock only."}
            if owner is not None:
                job["owner_id"] = owner
                algo.write_json(folder / "owners.json", {"owners": [owner]})
            algo.write_json(folder / "job.json", job)
            environment = os.environ.copy()
            environment["KITE_SESSION_PATH"] = str(self.auth.store.path)
            try:
                with (folder / "worker.log").open("w") as log:
                    process = subprocess.Popen([sys.executable, "-m", "backend.backtest_worker", identifier],
                        cwd=self.root, env=environment, stdin=subprocess.DEVNULL,
                        stdout=log, stderr=log, start_new_session=True)
                algo.atomic_text(folder / "worker.pid", str(process.pid))
            except OSError:
                job.update(state="failed", phase="failed", message="Could not start historical analysis. Try again.")
                algo.write_json(folder / "job.json", job)
                raise HTTPException(500, job["message"]) from None
        return self.status(identifier, user_id)

    def result(self, identifier, user_id=None):
        status = self.status(identifier, user_id)
        if status["state"] != "complete":
            raise HTTPException(409, "Analysis results are available after successful completion.")
        result = read_json(self.folder(identifier, user_id) / "result.json")
        if result is None:
            raise HTTPException(409, "The analysis result is unavailable. Start a new analysis.")
        return {**result, "management_update_required": result.get("management_rule_version") != MANAGEMENT_RULE_VERSION}

    def trade_chart(self, identifier, signal_date: dt.date, before: int = 30, after: int = 10, user_id=None):
        result = self.result(identifier, user_id)
        trade = next((row for row in result["trades"] if row["signal_date"] == signal_date.isoformat()), None)
        if trade is None:
            raise HTTPException(404, "This trade is not part of the selected analysis.")
        folder = self.folder(identifier, user_id)
        job = read_json(folder / "job.json", {})
        instrument = job.get("instrument", {})
        symbol, token = instrument.get("symbol", ""), str(instrument.get("instrument_token", ""))
        if not re.fullmatch(r"[A-Z0-9&._-]{1,32}", symbol) or not token.isdecimal():
            raise HTTPException(409, "Saved chart data is unavailable. Run a new historical analysis.")
        cached = read_json(folder / "history/daily" / f"{symbol}_{token}.json", {})
        try:
            if cached.get("symbol") != result["symbol"] or str(cached.get("instrument_token")) != token:
                raise ValueError
            bars = algo.candles_from_rows(cached["candles"], dt.date.min,
                                         dt.date.fromisoformat(result["period"]["through"]))
            signal_index = next(i for i, candle in enumerate(bars) if candle.date == signal_date)
            end_date = trade.get("exit_date") or trade.get("mark_date") or trade["signal_date"]
            end_index = next(i for i, candle in enumerate(bars) if candle.date.isoformat() == end_date)
        except (KeyError, TypeError, ValueError, StopIteration, algo.AlgoError):
            raise HTTPException(409, "Saved chart data is unavailable. Run a new historical analysis.") from None
        selected = bars[max(0, signal_index - before):end_index + after + 1]
        return {"symbol": result["symbol"], "signal_date": trade["signal_date"],
                "source": "Saved Kite daily candles from this analysis",
                "candles": [{"date": c.date.isoformat(), "open": c.open, "high": c.high,
                             "low": c.low, "close": c.close, "volume": c.volume} for c in selected],
                "levels": {key: trade.get(key) for key in (
                    "signal_price", "entry_date", "entry_price", "exit_date", "exit_price", "stop_loss", "target",
                    "initial_stop_loss", "effective_stop_loss", "breakeven_trigger_price", "breakeven_activated_date")}}


def install_backtests(app):
    service = BacktestService(app.state.auth)
    app.state.backtests = service
    router = APIRouter(prefix="/api/backtests")

    def user_id(request):
        identity = getattr(request.state, "account_identity", None) or {}
        return identity.get("id") if identity.get("role") == "user" else None

    @router.get("/options")
    def options(request: Request):
        return {"stocks": [{"symbol": m["symbol"], "company_name": m.get("company_name", "")}
                           for m in service.available_stocks()], "years": [1, 2, 3, 5], "default_years": 2,
                "defaults": BacktestRequest(symbol="EXAMPLE").model_dump(exclude={"symbol"}),
                "strategy_defaults": vars(algo.StrategyConfig())}

    @router.get("")
    def recent(request: Request):
        return {"jobs": service.recent(user_id(request))}

    @router.post("", status_code=202)
    def start(value: BacktestRequest, request: Request):
        return {"job": service.start(value, user_id(request))}

    @router.get("/{identifier}")
    def status(identifier: str, request: Request):
        return {"job": service.status(identifier, user_id(request))}

    @router.get("/{identifier}/result")
    def result(identifier: str, request: Request):
        return service.result(identifier, user_id(request))

    @router.get("/{identifier}/trades.csv")
    def export(identifier: str, request: Request):
        scope = user_id(request)
        service.result(identifier, scope)
        return FileResponse(service.folder(identifier, scope) / "trades.csv", media_type="text/csv",
                            filename="spicy-pips-historical-trades.csv")

    @router.get("/{identifier}/trades/{signal_date}/chart")
    def trade_chart(identifier: str, signal_date: dt.date, request: Request,
                    before: int = Query(default=30, ge=0, le=120),
                    after: int = Query(default=10, ge=0, le=60)):
        return service.trade_chart(identifier, signal_date, before, after, user_id(request))

    app.include_router(router)

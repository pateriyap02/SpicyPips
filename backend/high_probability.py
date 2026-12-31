"""Private, persistent recent-signal screening across Nifty Total Market."""
import asyncio
import calendar
import hashlib
import datetime as dt
import os
import json
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

import breakout_algo as algo
from trade_management import BREAKEVEN_RULE_VERSION, LEGACY_MANAGEMENT_RULE_VERSION
from backend.backtest import AnalysisSettings, BacktestRequest, analysis_dates, analyze, metrics
from backend.backtests import BacktestService, CSV_COLUMNS, MARKET_START_LOCK, has_active_job
from backend.terminal import ROOT, read_csv, read_json


SELECTION_POLICY = "weekly_top5_win_rate_v2"
WIN_RATE_BASIS = "profit_or_net_breakeven"
ANALYSIS_WINDOW_POLICIES = {"weekly_top5_win_rate_v1", SELECTION_POLICY}
WEEKLY_LIMIT = 5

DEFAULT_SETTINGS = json.loads((Path(__file__).with_name('high_probability_defaults.json')).read_text())


class HighProbabilityRequest(AnalysisSettings):
    profile: Literal["original", "balanced"] = DEFAULT_SETTINGS["profile"]
    days: int = Field(default=DEFAULT_SETTINGS["days"], ge=1, le=365, strict=True)
    years: Literal[1, 2, 3, 5] = DEFAULT_SETTINGS["years"]
    win_rate_above: float = Field(default=DEFAULT_SETTINGS["win_rate_above"], ge=0, le=100, allow_inf_nan=False)
    profit_factor_above: float = Field(default=DEFAULT_SETTINGS["profit_factor_above"], ge=0, le=1000000, allow_inf_nan=False)
    reward_risk: float = Field(default=DEFAULT_SETTINGS["reward_risk"], ge=0.1, le=100, allow_inf_nan=False)
    fee_bps: float = Field(default=DEFAULT_SETTINGS["fee_bps"], ge=0, le=1000, allow_inf_nan=False)
    slippage_bps: float = Field(default=DEFAULT_SETTINGS["slippage_bps"], ge=0, le=1000, allow_inf_nan=False)
    strategy: dict = Field(default_factory=lambda: dict(DEFAULT_SETTINGS["strategy"]))
    min_closed_trades: int = Field(default=DEFAULT_SETTINGS["min_closed_trades"], ge=1, le=10000, strict=True)


class WeeklyManagement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    breakeven_at_half_target: bool = Field(default=True, strict=True)
    target_shift_after_first_target: bool = Field(default=True, strict=True)

    def scan_request(self):
        defaults = HighProbabilityRequest()
        return defaults.model_copy(update={"strategy": {**defaults.strategy, **self.model_dump()}})


def normalized_settings(value):
    try:
        return HighProbabilityRequest.model_validate(value).model_dump()
    except (ValueError, TypeError):
        return None


def years_before(day, years):
    year = day.year - years
    return day.replace(year=year, day=min(day.day, calendar.monthrange(year, day.month)[1]))


def signal_history(period, signal_day, requested_years):
    """Use the longest covered window, determined without future trade outcomes."""
    first = dt.date.fromisoformat(period["first_eligible_session"]) if period.get("first_eligible_session") else None
    for years in (5, 3, 2, 1):
        if years > requested_years:
            continue
        start = years_before(signal_day, years)
        if first is None or first <= start + dt.timedelta(days=7):
            return {"history_years_used": years, "history_from": max(first or start, start).isoformat(),
                    "history_through": (signal_day - dt.timedelta(days=1)).isoformat(),
                    "history_fallback": years < requested_years}
    # A recent listing can still qualify with the available, warmed-up history.
    return {"history_years_used": None, "history_from": first.isoformat(),
            "history_through": (signal_day - dt.timedelta(days=1)).isoformat(), "history_fallback": True}


def matching_signals(report, request, end):
    """Score signals only against outcomes known before their signal close."""
    start = end - dt.timedelta(days=request.days - 1)
    trades = report["trades"]
    rows = []
    for trade in trades:
        signal_day = dt.date.fromisoformat(trade["signal_date"])
        if not start <= signal_day <= end or trade["status"] == "skipped":
            continue
        history = signal_history(report.get("period", {}), signal_day, request.years)
        prior = [t for t in trades if t["status"] == "closed" and t["exit_date"] < trade["signal_date"]
                 and history["history_from"] <= t["signal_date"] < trade["signal_date"]]
        summary = metrics(prior)
        count = summary["closed_trades"]
        win = 100 * (summary["winning_trades"] + summary["breakeven_trades"]) / count if count else None
        factor = summary["profit_factor"]
        rr = trade.get("planned_reward_risk") if trade.get("entry_price") is not None else trade.get("signal_reward_risk")
        if (summary["closed_trades"] >= request.min_closed_trades and win is not None
                and factor is not None and win > request.win_rate_above
                and factor > request.profit_factor_above and rr is not None and rr >= request.reward_risk):
            days = [t["holding_days"] for t in prior if t.get("holding_days") is not None]
            rows.append({**trade, **history, "win_rate_pct": win, "profit_factor": factor,
                         "closed_trades": count, "reward_risk": rr, "win_rate_basis": WIN_RATE_BASIS,
                         "profitable_trades": summary["winning_trades"], "breakeven_trades": summary["breakeven_trades"],
                         "losing_trades": summary["losing_trades"], "profitable_win_rate_pct": summary["win_rate_pct"],
                         "average_holding_sessions": summary["average_holding_sessions"],
                         "average_holding_days": sum(days) / len(days) if days else None})
    return rows


def select_weekly_signals(signals):
    """Rank across the entire universe, never independently within each stock."""
    groups = {}
    for row in signals:
        day = dt.date.fromisoformat(row["signal_date"])
        monday = (day - dt.timedelta(days=day.weekday())).isoformat()
        groups.setdefault(monday, {})[(row["symbol"], row["signal_date"])] = row
    selected = []
    for monday in sorted(groups, reverse=True):
        ranked = sorted(groups[monday].values(), key=lambda row: (
            -row["win_rate_pct"], -row["closed_trades"], -row["profit_factor"], row["signal_date"], row["symbol"]))
        selected.extend({**row, "week_start": monday, "weekly_rank": rank}
                        for rank, row in enumerate(ranked[:WEEKLY_LIMIT], 1))
    return selected


class HighProbabilityService(BacktestService):
    def __init__(self, auth, root=ROOT):
        super().__init__(auth, root)
        self.jobs = root / "data_cache/high_probability/jobs"

    def recent(self, user_id=None):
        return [job for job in super().recent(user_id)
                if not read_json(self.jobs / job["id"] / "job.json", {}).get("shared_prescan")]

    def prescan_settings(self, management=None):
        return (management or WeeklyManagement()).scan_request()

    def prescan_cache_path(self, management=None):
        request = self.prescan_settings(management)
        if request.model_dump() == HighProbabilityRequest().model_dump():
            return self.root / "data_cache/high_probability/prescanned.json"
        flags = request.strategy
        name = f"be_{int(flags['breakeven_at_half_target'])}_shift_{int(flags['target_shift_after_first_target'])}.json"
        return self.root / "data_cache/high_probability/variants" / name

    def prescanned(self, management=None):
        self.refresh_prescan(management, allow_start=False)
        defaults = self.prescan_settings(management).model_dump()
        cached = self._upgrade_prescan_snapshot(read_json(self.prescan_cache_path(management)), self.prescan_cache_path(management))
        if cached and normalized_settings(cached.get("settings")) != defaults:
            cached = None
        target = latest_weekday_cutoff()
        fresh = bool(cached and cached.get("selection_policy") == SELECTION_POLICY and cached.get("management_rule_version") == BREAKEVEN_RULE_VERSION and cached.get("universe", {}).get("index") == algo.UNIVERSE_NAME and normalized_settings(cached.get("settings")) == defaults and cached.get("checked_through", "") >= target.isoformat())
        progress = None
        for path in self.jobs.glob("*/job.json"):
            job = read_json(path, {})
            if job.get("shared_prescan") and normalized_settings(job.get("request")) == defaults and job.get("state") in {"queued", "running"}:
                progress = self.status(path.parent.name)
                if progress["state"] not in {"queued", "running"}:
                    progress = None
                break
        return {"state": "ready" if fresh else "refreshing" if progress else "waiting",
                "management_update_required": bool(cached and cached.get("management_rule_version") != BREAKEVEN_RULE_VERSION),
                "report": cached, "job": progress,
                "message": ("Latest available trading-day scan." if fresh else
                    "Updating the shared list. The previous scan remains visible." if cached else
                    "Use Fetch to prepare the weekly list for these trade-management settings.")}

    def refresh_prescan(self, management=None, *, allow_start=True):
        """Publish fixed weekly filters with one of four management combinations."""
        request = self.prescan_settings(management)
        defaults = request.model_dump()
        cache_path = self.prescan_cache_path(management)
        target = latest_weekday_cutoff()
        cached = read_json(cache_path, {})
        if cached.get("selection_policy") == SELECTION_POLICY and cached.get("management_rule_version") == BREAKEVEN_RULE_VERSION and cached.get("universe", {}).get("index") == algo.UNIVERSE_NAME and normalized_settings(cached.get("settings")) == defaults and cached.get("checked_through", "") >= target.isoformat():
            self._prune_saved_signals(cache_path)
            return
        paths = sorted(self.jobs.glob("*/job.json"), key=lambda path: path.stat().st_mtime, reverse=True)
        for path in paths:
            job = read_json(path, {})
            if normalized_settings(job.get("request")) != defaults or job.get("through", "") < target.isoformat():
                continue
            if job.get("state") == "complete":
                report = read_json(path.parent / "result.json", {})
                if report.get("selection_policy") != SELECTION_POLICY or report.get("management_rule_version") != BREAKEVEN_RULE_VERSION or report.get("universe", {}).get("index") != algo.UNIVERSE_NAME:
                    continue
                trading_day = report.get("latest_trading_day")
                if not trading_day:
                    # Older saved scans did not record the actual trading day.
                    dates = []
                    for history in (path.parent / "history/daily").glob("*.json"):
                        candles = read_json(history, {}).get("candles", [])
                        dates.extend(row[0][:10] for row in candles[-5:] if row[0][:10] <= job["through"])
                    trading_day = max(dates, default=None)
                if not trading_day or not report.get("universe"):
                    continue
                public_report = {key: report[key] for key in
                    ("universe", "settings", "strategy", "selection_policy", "management_rule_version", "win_rate_basis", "weekly_limit", "analysis_from", "run_status", "analyzed_count", "error_count", "errors", "completed_at")
                    if key in report}
                week_start = dt.date.fromisoformat(trading_day)
                week_start -= dt.timedelta(days=week_start.weekday())
                public_report.update(from_date=week_start.isoformat(), through=trading_day,
                    checked_through=job["through"],
                    signals=[row for row in report.get("signals", []) if week_start.isoformat() <= row["signal_date"] <= trading_day])
                public_report = self._store_prescan_snapshot(public_report, path.parent.name)
                algo.write_json(cache_path, public_report)
                self._prune_saved_signals(cache_path)
                return
            if job.get("state") in {"queued", "running"}:
                if has_active_job(self.root, ["high_probability"]):
                    return
            if job.get("state") == "failed" and job.get("shared_prescan"):
                finished = job.get("finished_at")
                if finished and (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(finished)).total_seconds() < 900:
                    return
        if allow_start:
            self.start(request, shared_prescan=True)

    def _prune_saved_signals(self, cache_path):
        """Retire superseded shortlist copies only after a complete list is published."""
        with MARKET_START_LOCK, self.lock:
            latest = read_json(cache_path, {})
            snapshot_id = latest.get('snapshot_id', '')
            folder = self.root / 'data_cache/high_probability/prescans'
            if (latest.get('run_status') != 'complete' or not isinstance(latest.get('signals'), list)
                    or not re.fullmatch(r'[a-f0-9]{32}', snapshot_id)
                    or read_json(folder / f'{snapshot_id}.json', {}).get('report') != latest
                    or normalized_settings(latest.get('settings')) is None):
                return
            # Each management combination retains its own currently published list.
            pointers = [self.root / 'data_cache/high_probability/prescanned.json',
                        *(self.root / 'data_cache/high_probability/variants').glob('*.json')]
            retained = {read_json(path, {}).get('snapshot_id') for path in pointers}
            retained.add(snapshot_id)
            published_at = cache_path.stat().st_mtime_ns
            settings = normalized_settings(latest.get('settings'))
            for path in folder.glob('*.json'):
                if path.stem in retained:
                    continue
                saved = read_json(path, {}).get('report', {})
                if normalized_settings(saved.get('settings')) != settings:
                    continue
                try:
                    # Do not retire a newer snapshot awaiting publication.
                    if path.stat().st_mtime_ns <= published_at:
                        path.unlink(missing_ok=True)
                except OSError:
                    continue  # A cleanup failure must not discard the new list.

    def _store_prescan_snapshot(self, report, source_id):
        """Publish an opaque immutable handle; source job/owner metadata stay internal."""
        public_fields = {"universe", "settings", "strategy", "run_status", "analyzed_count", "error_count",
                         "errors", "completed_at", "from_date", "through", "checked_through", "signals",
                         "selection_policy", "management_rule_version", "win_rate_basis", "weekly_limit", "analysis_from"}
        public = {key: value for key, value in report.items() if key in public_fields}
        fingerprint = hashlib.sha256(json.dumps(public, sort_keys=True).encode()).hexdigest()
        snapshot_id = uuid.uuid5(uuid.NAMESPACE_URL, f"myalgo-prescan:{source_id}:{fingerprint}").hex
        public["snapshot_id"] = snapshot_id
        target = self.root / "data_cache/high_probability/prescans" / f"{snapshot_id}.json"
        if not target.exists():
            algo.write_json(target, {"source_id": source_id, "report": public})
        return public

    def _upgrade_prescan_snapshot(self, cached, cache_path=None):
        if not isinstance(cached, dict) or cached.get("snapshot_id"):
            return cached
        # Resolve only the exact completed scan represented by the legacy cache.
        # Matching settings/date alone is insufficient when scans were rerun.
        with self.lock:
            for path in sorted(self.jobs.glob("*/job.json"), key=lambda p: p.stat().st_mtime, reverse=True):
                job = read_json(path, {})
                if (job.get("state") != "complete" or job.get("through") != cached.get("checked_through")
                        or normalized_settings(job.get("request")) != normalized_settings(cached.get("settings"))):
                    continue
                source = read_json(path.parent / "result.json", {})
                if normalized_settings(source.get("settings")) != normalized_settings(cached.get("settings")):
                    continue
                if cached.get("completed_at") and source.get("completed_at") != cached["completed_at"]:
                    continue
                signals = [row for row in source.get("signals", []) if (cached.get("from_date", cached.get("through")) <= row.get("signal_date", "") <= cached.get("through", ""))]
                if signals != cached.get("signals", []):
                    continue
                public = self._store_prescan_snapshot(cached, path.parent.name)
                # Do not overwrite a newer publication created during this lookup.
                cache_path = cache_path or self.root / "data_cache/high_probability/prescanned.json"
                if read_json(cache_path) == cached:
                    algo.write_json(cache_path, public)
                return public
        return cached

    def stock_analysis(self, identifier, symbol, signal_date, user_id=None):
        """Materialize a private ledger using this scan's exact saved candles/settings."""
        result = self.result(identifier, user_id)
        folder = self.folder(identifier, user_id)
        return self._stock_analysis(folder, result, symbol, signal_date, user_id, "private_scan")

    def prescanned_stock_analysis(self, snapshot_id, symbol, signal_date, user_id=None):
        if not re.fullmatch(r"[a-f0-9]{32}", snapshot_id):
            raise HTTPException(404, "This prescanned trade list is unavailable.")
        snapshot = read_json(self.root / "data_cache/high_probability/prescans" / f"{snapshot_id}.json", {})
        public = snapshot.get("report", {})
        match = next((row for row in public.get("signals", [])
                      if row.get("symbol") == symbol and row.get("signal_date") == signal_date.isoformat()), None)
        if match is None:
            raise HTTPException(404, "This signal is not part of the selected prescanned list.")
        source_id = snapshot.get("source_id", "")
        if not re.fullmatch(r"[a-f0-9]{32}", source_id):
            raise HTTPException(409, "Saved source history is unavailable. Wait for the next prescan.")
        folder = self.jobs / source_id
        job = read_json(folder / "job.json", {})
        result = read_json(folder / "result.json", {})
        if (job.get("state") != "complete" or result.get("through") != public.get("checked_through")
                or normalized_settings(job.get("request")) != normalized_settings(public.get("settings"))
                or normalized_settings(result.get("settings")) != normalized_settings(public.get("settings"))
                or (public.get("completed_at") and result.get("completed_at") != public["completed_at"])):
            raise HTTPException(409, "The saved prescan source has changed. Wait for the next prescan.")
        saved_match = next((row for row in result.get("signals", [])
                            if row.get("symbol") == symbol and row.get("signal_date") == signal_date.isoformat()), None)
        if saved_match != match:
            raise HTTPException(409, "The saved prescan source has changed. Wait for the next prescan.")
        return self._stock_analysis(folder, result, symbol, signal_date, user_id, "shared_prescan")

    def _stock_analysis(self, folder, result, symbol, signal_date, user_id, kind):
        selected = next((row for row in result.get("signals", [])
                         if row.get("symbol") == symbol and row.get("signal_date") == signal_date.isoformat()), None)
        if selected is None:
            raise HTTPException(404, "This signal is not part of the selected scan.")
        instrument = next((row for row in read_csv(folder / "universe_mapping.csv") if row.get("symbol") == symbol), None)
        if (not instrument or not re.fullmatch(r"[A-Z0-9&._-]{1,32}", symbol)
                or not str(instrument.get("instrument_token", "")).isdecimal()):
            raise HTTPException(409, "Saved stock history is unavailable. Run a new scan.")
        job = read_json(folder / "job.json", {})
        try:
            settings = HighProbabilityRequest.model_validate(job["request"])
            if (normalized_settings(result.get("settings")) != settings.model_dump()
                    or job.get("through") != result.get("through")):
                raise ValueError
            strategy = result["strategy"]
            if not isinstance(strategy, dict) or not strategy or strategy.get("reward_risk") != settings.reward_risk:
                raise ValueError
            # The full saved strategy prevents later changes in strategy defaults
            # from changing the report for an older scan.
            execution = settings.model_dump(include={"quantity", "fee_bps", "slippage_bps", "position_mode", "same_bar_policy"})
            analysis = BacktestRequest(symbol=symbol, years=settings.years, strategy=strategy, **execution)
            end = dt.date.fromisoformat(result["through"])
            start, _ = analysis_dates(settings.years, dt.datetime.combine(end, dt.time(16), tzinfo=algo.IST))
            if result.get("selection_policy") in ANALYSIS_WINDOW_POLICIES:
                start = dt.date.fromisoformat(result["analysis_from"])
            elif settings.profile == "balanced":
                start -= dt.timedelta(days=settings.days - 1)
            if not start <= signal_date <= end:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise HTTPException(409, "Saved scan settings are unavailable. Run a new scan.") from None
        name = f"{symbol}_{instrument['instrument_token']}.json"
        source = folder / "history/daily" / name
        cached = read_json(source, {})
        if (cached.get("source") != "Kite Connect" or cached.get("symbol") != symbol
                or str(cached.get("instrument_token")) != str(instrument["instrument_token"])):
            raise HTTPException(409, "Saved stock history is unavailable. Run a new scan.")
        owner = self.owner_key(user_id)
        manifest = hashlib.sha256(json.dumps({"request": analysis.model_dump(), "from": start.isoformat(),
            "through": end.isoformat(), "profile": settings.profile,
            "management_rule_version": result.get("management_rule_version") or LEGACY_MANAGEMENT_RULE_VERSION}, sort_keys=True).encode()).hexdigest()
        key = f"myalgo-high-probability:{kind}:{folder.name}:{symbol}:{signal_date}:{owner}:{manifest}"
        child_id = uuid.uuid5(uuid.NAMESPACE_URL, key).hex
        target = self.root / "data_cache/backtests/jobs" / child_id
        context = {"kind": kind, "profile": settings.profile, "scan_settings": settings.model_dump(),
                   "matched_signal_date": signal_date.isoformat(),
                   "signal_window": {"from": result.get("from"), "through": result["through"]},
                   "signal_plan": {key: selected.get(key) for key in
                       ("symbol", "signal_date", "signal_price", "entry_price", "entry_date", "stop_loss", "target", "reward_risk", "status")},
                   "prior_statistics": {key: selected.get(key) for key in
                       ("win_rate_pct", "profit_factor", "closed_trades", "reward_risk", "average_holding_sessions",
                        "average_holding_days", "history_years_used", "history_from", "history_through", "history_fallback",
                        "win_rate_basis", "profitable_trades", "breakeven_trades", "losing_trades", "profitable_win_rate_pct")}}
        with MARKET_START_LOCK, self.lock:
            if read_json(target / "job.json", {}).get("state") != "complete":
                try:
                    bars = algo.candles_from_rows(cached["candles"], dt.date.min, end)
                    report = analyze(bars, instrument, analysis, start, end,
                                     management_rule_version=result.get("management_rule_version") or LEGACY_MANAGEMENT_RULE_VERSION)
                    if not any(row.get("signal_date") == signal_date.isoformat() for row in report.get("trades", [])):
                        raise ValueError
                except (KeyError, TypeError, ValueError, algo.AlgoError):
                    raise HTTPException(409, "Saved stock history could not be analyzed. Run a new scan.") from None
                report.update(id=child_id, data_source="Saved Kite history from high probability scan",
                              completed_at=algo.now_ist().isoformat(), source_context=context)
                (target / "history/daily").mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target / "history/daily" / name)
                algo.write_json(target / "result.json", report)
                algo.write_csv(target / "trades.csv", CSV_COLUMNS, report["trades"])
                child = {"id": child_id, "symbol": symbol, "years": settings.years,
                    "state": "complete", "phase": "complete", "from": start.isoformat(), "through": end.isoformat(),
                    "request": analysis.model_dump(), "instrument": instrument, "source_context": context,
                    "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "message": "Historical trade log created using the selected scan's saved parameters and candles."}
                if owner is not None:
                    child["owner_id"] = owner
                    algo.write_json(target / "owners.json", {"owners": [owner]})
                algo.write_json(target / "job.json", child)
            else:
                # Add the source signal's original levels to older linked reports
                # without changing their saved trades, results or qualification basis.
                for name in ('result.json', 'job.json'):
                    saved = read_json(target / name, {})
                    saved_context = saved.get('source_context')
                    if isinstance(saved_context, dict) and 'signal_plan' not in saved_context:
                        saved_context['signal_plan'] = context['signal_plan']
                        algo.write_json(target / name, saved)
        return {"job": BacktestService(self.auth, self.root).status(child_id, user_id)}

    def start(self, request, user_id=None, *, shared_prescan=False):
        status = self.auth.status()
        if not status.connected:
            raise HTTPException(503 if status.state == "unavailable" else 401, "Connect to Kite before scanning high probability trades.")
        start, end = analysis_dates(request.years)
        owner = self.owner_key(user_id)
        payload = request.model_dump()
        with MARKET_START_LOCK, self.lock:
            for path in self.jobs.glob("*/job.json"):
                existing = read_json(path, {})
                if existing.get("state") not in {"queued", "running"}:
                    continue
                if owner not in self.folder_owners(path.parent, existing):
                    if has_active_job(self.root, ["high_probability"]):
                        raise HTTPException(409, "A high probability scan is already running. Wait for it to finish.")
                    continue
                current = self.status(path.parent.name, user_id)
                if current["state"] in {"queued", "running"}:
                    if existing.get("request") == payload and existing.get("through") == end.isoformat() and existing.get("configured_universe") == algo.UNIVERSE_NAME and existing.get("selection_policy") == SELECTION_POLICY:
                        return current
                    raise HTTPException(409, "A high probability scan is running. Wait for it to finish.")
            if has_active_job(self.root, ["terminal", "screenings", "backtests"]):
                raise HTTPException(409, "A market scan or historical analysis is running. Wait for it to finish.")
            identifier = uuid.uuid4().hex
            folder = self.jobs / identifier
            folder.mkdir(parents=True)
            job = {"id": identifier, "state": "queued", "phase": "preparing", "request": payload,
                   "management_rule_version": BREAKEVEN_RULE_VERSION,
                   "shared_prescan": shared_prescan, "configured_universe": algo.UNIVERSE_NAME, "selection_policy": SELECTION_POLICY,
                   "years": request.years, "from": start.isoformat(), "through": end.isoformat(),
                   "total": 750, "completed": 0, "qualified": 0, "last_symbol": None,
                   "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                   "message": "Preparing the Nifty Total Market high probability scan."}
            if owner is not None:
                job["owner_id"] = owner
                algo.write_json(folder / "owners.json", {"owners": [owner]})
            algo.write_json(folder / "job.json", job)
            environment = os.environ.copy()
            environment["KITE_SESSION_PATH"] = str(self.auth.store.path)
            try:
                with (folder / "worker.log").open("w") as log:
                    process = subprocess.Popen([sys.executable, "-m", "backend.high_probability_worker", identifier],
                        cwd=self.root, env=environment, stdin=subprocess.DEVNULL,
                        stdout=log, stderr=log, start_new_session=True)
                algo.atomic_text(folder / "worker.pid", str(process.pid))
            except OSError:
                job.update(state="failed", message="Could not start the scan. Try again.")
                algo.write_json(folder / "job.json", job)
                raise HTTPException(500, job["message"]) from None
            return self.status(identifier, user_id)


def latest_weekday_cutoff():
    _, end = analysis_dates(2)
    while end.weekday() >= 5:
        end -= dt.timedelta(days=1)
    return end


async def prescan_loop(app):
    while True:
        try:
            ready = await asyncio.to_thread(app.state.terminal_access.status)
            if ready.get("available"):
                await asyncio.to_thread(app.state.high_probability.refresh_prescan)
        except Exception:
            # Transient broker failures or another market job can delay refresh.
            # The previous completed shared result stays available.
            pass
        await asyncio.sleep(60)


def install_high_probability(app):
    service = HighProbabilityService(app.state.auth)
    app.state.high_probability = service
    router = APIRouter(prefix="/api/backtests/high-probability")

    def scope(request):
        identity = getattr(request.state, "account_identity", None) or {}
        return identity.get("id") if identity.get("role") == "user" else None

    @router.get("/options")
    def options():
        calibration = read_json(Path(__file__).with_name("high_probability_calibration.json"))
        profiles = [read_json(Path(__file__).with_name("strategy_profiles") / f"{name}.json") for name in ("original", "balanced")]
        return {"defaults": HighProbabilityRequest().model_dump(), "calibration": calibration,
                "selection": {"policy": SELECTION_POLICY, "win_rate_basis": WIN_RATE_BASIS, "weekly_limit": WEEKLY_LIMIT},
                "presets": [{"id": "weekly_top5", "label": "Weekly top five · 5-year history", "status": "default",
                             "settings": HighProbabilityRequest().model_dump()}, *[profile for profile in profiles if profile]]}

    @router.get("")
    def recent(request: Request):
        return {"jobs": service.recent(scope(request))}

    @router.post("", status_code=202)
    def start(value: HighProbabilityRequest, request: Request):
        return {"job": service.start(value, scope(request))}

    @router.get("/prescanned")
    def prescanned(breakeven_at_half_target: bool | None = Query(default=None),
                   target_shift_after_first_target: bool | None = Query(default=None)):
        if breakeven_at_half_target is None and target_shift_after_first_target is None:
            return service.prescanned()
        flags = {key: value for key, value in {
            "breakeven_at_half_target": breakeven_at_half_target,
            "target_shift_after_first_target": target_shift_after_first_target}.items() if value is not None}
        return service.prescanned(WeeklyManagement(**flags))

    @router.post("/prescanned/refresh")
    async def refresh_prescanned(request: Request):
        body = await request.body()
        try:
            management = WeeklyManagement.model_validate_json(body) if body else None
        except ValueError:
            raise HTTPException(422, "Only the two weekly trade-management switches can be changed.") from None
        if management is None:
            await asyncio.to_thread(service.refresh_prescan)
            return await asyncio.to_thread(service.prescanned)
        await asyncio.to_thread(service.refresh_prescan, management)
        return await asyncio.to_thread(service.prescanned, management)

    @router.post("/prescanned/{snapshot_id}/stocks/{symbol}/analysis")
    def prescanned_stock_analysis(snapshot_id: str, symbol: str, request: Request, signal_date: dt.date = Query(...)):
        return service.prescanned_stock_analysis(snapshot_id, symbol, signal_date, scope(request))

    @router.post("/{identifier}/stocks/{symbol}/analysis")
    def stock_analysis(identifier: str, symbol: str, request: Request, signal_date: dt.date = Query(...)):
        return service.stock_analysis(identifier, symbol, signal_date, scope(request))

    @router.get("/{identifier}")
    def status(identifier: str, request: Request):
        return {"job": service.status(identifier, scope(request))}

    @router.get("/{identifier}/result")
    def result(identifier: str, request: Request):
        return service.result(identifier, scope(request))

    app.include_router(router)

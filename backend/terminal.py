"""Public market-data views and reload-safe scanner jobs. Never returns credentials."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from breakout_algo import StrategyConfig, atomic_text, write_json
from trade_management import MANAGEMENT_RULE_VERSION


ROOT = Path(__file__).resolve().parent.parent
LOGO_HEADERS = {
    "Cache-Control": "public, max-age=86400",
    "X-Content-Type-Options": "nosniff",
    # A directly opened third-party SVG must not execute scripts on our origin.
    "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:",
}


def read_json(path: Path, fallback=None):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return fallback


def read_csv(path: Path) -> list[dict]:
    try:
        with path.open(newline="", encoding="utf-8-sig") as stream:
            return list(csv.DictReader(stream))
    except OSError:
        return []


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError):
        return None


def public_isin(value):
    value = value.strip().upper() if isinstance(value, str) else ""
    return value if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", value) else ""


def public_signal(row: dict) -> dict:
    outcome = row.get("observed_outcome", "")
    state = ("ambiguous" if "ambiguous" in outcome else "stop_touched" if "stop" in outcome
             else "target_touched" if "target" in outcome and "neither" not in outcome else "unresolved")
    if outcome.startswith("neither"):
        state = "unresolved"
    return {"symbol": row.get("Stock name"), "company_name": row.get("company_name", ""),
            "signal_date": row.get("signal_date"), "entry": number(row.get("Entry price")),
            "stop_loss": (number(row.get("Entry price")) if str(row.get("breakeven_activated", "False")).lower() == "true" else number(row.get("initial_stop_loss")) or number(row.get("Stop loss"))), "target": number(row.get("Target price")),
            "scenario": row.get("scenario", ""), "reference_kind": row.get("reference_kind", ""),
            "reference_price": number(row.get("reference_price")),
            "reference_tests": number(row.get("reference_tests")),
            "range_start": row.get("range_start", ""), "range_end": row.get("range_end", ""),
            "range_bars": number(row.get("range_bars")), "range_height": number(row.get("range_height_at_entry")),
            "volume_ratio": number(row.get("volume_ratio")), "risk_reward": number(row.get("risk_reward")),
            "prior_atr": number(row.get("prior_atr")), "stop_source": row.get("stop_source", ""),
            "target_source": row.get("target_source", ""),
            "initial_target": number(row.get("initial_target_price")),
            "extension_target": number(row.get("extension_target_price")),
            "target_shift_enabled": str(row.get("target_shift_enabled", "False")).lower() == "true",
            "target_shift_activated": str(row.get("target_shift_activated", "False")).lower() == "true",
            "original_target_stop_activated": str(row.get("original_target_stop_activated", "False")).lower() == "true",
            "original_target_exit_activated": str(row.get("original_target_exit_activated", "False")).lower() == "true",
            "management_rule_version": row.get("management_rule_version"),
            "breakeven_enabled": str(row.get("breakeven_enabled", "True")).lower() == "true",
            "breakeven_activated": str(row.get("breakeven_activated", "False")).lower() == "true",
            "outcome": outcome, "outcome_state": state,
            "outcome_date": row.get("outcome_date", "")}


class TerminalService:
    def __init__(self, auth, root: Path = ROOT):
        self.auth, self.root = auth, root
        self.jobs = root / "data_cache/terminal/jobs"
        self.lock = threading.Lock()
        self.ticker_lock = threading.Lock()
        self.ticker_snapshot = None
        self.ticker_last_attempt = 0.0

    def latest_run(self):
        candidates = []
        for path in (self.root / "results").glob("*/run.json"):
            report = read_json(path, {})
            if report.get("status") in {"complete", "partial"} and (path.parent / "signals_audit.csv").is_file():
                try:
                    finished = dt.datetime.fromisoformat(report["completed_at"]).timestamp()
                except (ValueError, KeyError):
                    finished = path.stat().st_mtime
                candidates.append((finished, path.parent, report))
        if candidates:
            _, directory, report = max(candidates, key=lambda row: row[0])
            return directory, report
        return None, {}

    def mapping(self, run=None):
        path = run / "universe_mapping.csv" if run else self.root / "data_cache/universe_mapping.csv"
        return read_csv(path)

    def workspace_mapping(self, run=None):
        metadata = read_json(self.root / "data_cache/universe_metadata.json", {})
        current = self.mapping() if metadata.get("index") == "Nifty Total Market" else []
        return current or self.mapping(run)

    def current_job(self):
        for path in sorted(self.jobs.glob("*/job.json"), reverse=True):
            job = read_json(path, {})
            if not job:
                continue
            state = job.get("state", "failed")
            if state in {"queued", "running"}:
                pid_text = (path.parent / "worker.pid")
                try:
                    pid = int(pid_text.read_text())
                    os.kill(pid, 0)
                except PermissionError:
                    pass  # An existing process can be unsignalable from a restricted observer.
                except (OSError, ValueError):
                    started = dt.datetime.fromisoformat(job["started_at"])
                    if (dt.datetime.now(dt.timezone.utc) - started).total_seconds() > 15:
                        job.update(state="failed", message="The scan was interrupted. Refresh to retry; the previous results are still available.")
                        write_json(path, job)
            report = read_json(self.root / "results" / job.get("run_name", "") / "run.json", {})
            completed = len(report.get("coverage", [])) + len(report.get("errors", []))
            total = int(report.get("universe", {}).get("mapped", read_json(self.root / "data_cache/universe_metadata.json", {}).get("mapped", 750)))
            phase = report.get("status", "preparing") if job.get("state") == "running" else job.get("state")
            return {"id": job.get("id"), "state": job.get("state"), "phase": phase,
                    "completed": completed, "total": total, "started_at": job.get("started_at"),
                    "finished_at": job.get("finished_at"), "message": job.get("message", ""),
                    "strategy": job.get("strategy", {}),
                    "last_symbol": report.get("coverage", [{}])[-1].get("symbol") if report.get("coverage") else None}
        return None

    def start(self, signal_days: int, breakeven_at_half_target: bool = True,
              target_shift_after_first_target: bool = False):
        status = self.auth.status()
        if not status.connected:
            raise HTTPException(401 if status.state != "unavailable" else 503, status.message)
        from backend.backtests import MARKET_START_LOCK, has_active_job
        with MARKET_START_LOCK, self.lock:
            if has_active_job(self.root, ["screenings", "backtests", "high_probability"]):
                raise HTTPException(409, "A historical analysis is running. Wait for it to finish before refreshing the shared market scan.")
            current = self.current_job()
            if current and current["state"] in {"running", "queued"}:
                return current
            identifier = uuid.uuid4().hex
            now = dt.datetime.now(dt.timezone.utc)
            folder = self.jobs / (now.strftime("%Y%m%d_%H%M%S_") + identifier)
            folder.mkdir(parents=True)
            job = {"id": identifier, "state": "queued", "started_at": now.isoformat(),
                   "run_name": "scan_" + now.strftime("%Y%m%d_%H%M%S_") + identifier[:8],
                   "signal_days": signal_days,
                   "strategy": {"breakeven_at_half_target": breakeven_at_half_target,
                                "target_shift_after_first_target": target_shift_after_first_target},
                   "message": "Preparing a fresh universe and Kite data download."}
            write_json(folder / "job.json", job)
            environment = os.environ.copy()
            environment["KITE_SESSION_PATH"] = str(self.auth.store.path)
            try:
                with (folder / "worker.log").open("w") as log:
                    process = subprocess.Popen([sys.executable, "-m", "backend.scan_worker", str(folder.name)],
                        cwd=self.root, env=environment, stdin=subprocess.DEVNULL,
                        stdout=log, stderr=log, start_new_session=True)
                atomic_text(folder / "worker.pid", str(process.pid))
            except OSError:
                job.update(state="failed", message="Could not start the scan. Please try again.")
                write_json(folder / "job.json", job)
                raise HTTPException(500, job["message"]) from None
            return self.current_job()

    def snapshot(self):
        run, report = self.latest_run()
        metadata = read_json(self.root / "data_cache/universe_metadata.json", {})
        current_mapping = self.mapping() if metadata.get("index") == "Nifty Total Market" else []
        mapping = current_mapping or self.mapping(run)
        signals = [public_signal(row) for row in read_csv(run / "signals_audit.csv")] if run else []
        signals = sorted(sorted(signals, key=lambda row: row["symbol"] or ""),
                         key=lambda row: row["signal_date"] or "", reverse=True)
        if current_mapping:
            current_symbols = {row["symbol"] for row in current_mapping}
            signals = [row for row in signals if row["symbol"] in current_symbols]
        selected = {row["symbol"]: row for row in signals}
        quotes = read_json(self.root / "data_cache/terminal/quotes.json", {})
        quote_rows = quotes.get("stocks", {})
        exclusions = {row["symbol"]: row.get("reason", "") for row in report.get("exclusions", [])}
        stocks = []
        for member in mapping:
            symbol = member["symbol"]
            raw_quote = quote_rows.get(symbol)
            quote = {key: raw_quote.get(key) for key in (
                "last_price", "previous_close", "change_pct", "volume", "as_of", "source")} if raw_quote else None
            if not quote:
                cached = read_json(self.root / "data_cache/daily" / f"{symbol}_{member['instrument_token']}.json", {})
                candles = cached.get("candles", [])
                last, previous = (candles[-1], candles[-2]) if len(candles) > 1 else ((candles[0], None) if candles else (None, None))
                price, previous_close = (number(last[4]) if last else None), (number(previous[4]) if previous else None)
                quote = {"last_price": price, "previous_close": previous_close,
                         "change_pct": (price / previous_close - 1) * 100 if price and previous_close else None,
                         "volume": number(last[5]) if last else None,
                         "as_of": last[0][:10] if last else None, "source": "daily_close"}
            stocks.append({"symbol": symbol, "company_name": member.get("company_name", ""),
                           "isin": public_isin(member.get("isin")),
                           "series": member.get("series", "EQ"), "selected": symbol in selected,
                           "signal": selected.get(symbol), "quote": quote,
                           "exclusion_reason": exclusions.get(symbol, "")})
        return {"stocks": stocks, "signals": signals,
                "summary": {"universe": report.get("universe", {}).get("index", "Saved universe"), "configured_universe": "Nifty Total Market",
                            "needs_universe_refresh": bool(run and report.get("universe", {}).get("index") != "Nifty Total Market"),
                            "needs_management_refresh": bool(run and report.get("management_rule_version") != MANAGEMENT_RULE_VERSION),
                            "universe_count": len(stocks),
                            "selected_count": len(signals), "scanned_count": report.get("downloaded_stocks", 0),
                            "latest_session": report.get("latest_market_session"),
                            "window_start": report.get("signal_window_start"),
                            "signal_sessions": report.get("actual_signal_sessions", 20),
                            "completed_at": report.get("completed_at"),
                            "run_status": report.get("status", "not_scanned"),
                            "source_constituent_count": metadata.get("constituents", len(stocks)) if current_mapping else report.get("universe", {}).get("constituents", len(stocks)),
                            "unmapped_count": len(metadata.get("unmapped", [])) if current_mapping else report.get("unmapped_count", 0),
                            "error_count": len(report.get("errors", [])),
                            "quote_updated_at": quotes.get("fetched_at")},
                "settings": report.get("settings", vars(StrategyConfig())), "job": self.current_job()}

    @staticmethod
    def _ticker_datetime(value):
        if isinstance(value, dt.datetime):
            parsed = value
        elif isinstance(value, str):
            try:
                parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return None
        else:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo("Asia/Kolkata"))
        return parsed

    @staticmethod
    def _ticker_row(label, key, quote):
        if not isinstance(quote, dict):
            return None
        last_price = number(quote.get("last_price"))
        previous_close = number((quote.get("ohlc") or {}).get("close"))
        if last_price is None:
            return None
        change_pct = ((last_price / previous_close) - 1) * 100 if previous_close else None
        timestamp = quote.get("timestamp") or quote.get("last_trade_time")
        if hasattr(timestamp, "isoformat"):
            timestamp = timestamp.isoformat()
        return {"symbol": key.rsplit(":", 1)[-1], "label": label,
                "last_price": last_price, "previous_close": previous_close,
                "change_pct": change_pct, "as_of": timestamp}

    def _ticker_response(self, now=None):
        now = now or dt.datetime.now(ZoneInfo("Asia/Kolkata"))
        if not self.ticker_snapshot:
            return {"state": "unavailable", "message": "Kite market quotes are unavailable.",
                    "indices": [], "gainers": [], "losers": [], "fetched_at": None, "source": "kite_quote"}
        result = dict(self.ticker_snapshot)
        if not result.get("indices") and not result.get("gainers") and not result.get("losers"):
            result.update(state="unavailable", message="Kite returned no market quote values.", age_seconds=None)
            return result
        fetched = self._ticker_datetime(result.get("fetched_at"))
        age = (now - fetched).total_seconds() if fetched else float("inf")
        index_times = [self._ticker_datetime(row.get("as_of")) for row in result["indices"]]
        recent_index = any(stamp and stamp.date() == now.date() and -60 <= (now - stamp).total_seconds() <= 180
                           for stamp in index_times)
        in_session = now.weekday() < 5 and dt.time(9, 15) <= now.time().replace(tzinfo=None) <= dt.time(15, 30)
        if age > 90:
            result["state"] = "stale"
        elif in_session and recent_index:
            result["state"] = "live"
        else:
            result["state"] = "closed"
        result["age_seconds"] = max(0, int(age)) if math.isfinite(age) else None
        return result

    def _cached_ticker_response(self):
        result = self._ticker_response()
        has_quotes = bool(result.get("indices") or result.get("gainers") or result.get("losers"))
        result["state"] = "stale" if has_quotes else "unavailable"
        if not has_quotes:
            result["message"] = "Kite market quotes are temporarily unavailable."
        return result

    def market_ticker(self):
        """Return shared, timestamped Kite quote snapshots without exposing credentials."""
        now_mono = time.monotonic()
        with self.ticker_lock:
            if self.ticker_snapshot and now_mono - self.ticker_last_attempt < 45:
                try:
                    session = self.auth.store.load()
                    if session is None:
                        return self._cached_ticker_response()
                    expires_at = session.expires_at
                    if expires_at.tzinfo is None:
                        expires_at = expires_at.replace(tzinfo=dt.timezone.utc)
                    if expires_at <= dt.datetime.now(dt.timezone.utc):
                        return self._cached_ticker_response()
                except Exception:
                    return self._cached_ticker_response()
                return self._ticker_response()
            if not self.ticker_snapshot and now_mono - self.ticker_last_attempt < 10:
                return self._ticker_response()
            self.ticker_last_attempt = now_mono
            try:
                status = self.auth.status()
                if not status.connected:
                    return self._cached_ticker_response()
                session = self.auth.store.load()
                if session is None or session.expires_at <= dt.datetime.now(dt.timezone.utc):
                    return self._cached_ticker_response()
                client = self.auth.client_factory(api_key=session.api_key, timeout=10)
                client.set_access_token(session.access_token)

                indices = [
                    ("Nifty", "NSE:NIFTY 50"),
                    ("Sensex", "BSE:SENSEX"),
                    ("Bank Nifty", "NSE:NIFTY BANK"),
                ]
                run, _ = self.latest_run()
                members = self.workspace_mapping(run)
                stock_keys = []
                key_to_member = {}
                for member in members:
                    kite_symbol = member.get("kite_symbol") or member.get("symbol")
                    symbol = member.get("symbol")
                    key = f"NSE:{kite_symbol}" if kite_symbol and symbol else None
                    if key and key not in key_to_member:
                        stock_keys.append(key)
                        key_to_member[key] = member

                index_keys = [key for _, key in indices]
                requests = index_keys + stock_keys
                quotes = {}
                for offset in range(0, len(requests), 500):
                    if offset:
                        time.sleep(1.05)  # Kite quote requests are rate-limited to one per second.
                    quotes.update(client.quote(requests[offset:offset + 500]))

                index_rows = [self._ticker_row(label, key, quotes.get(key)) for label, key in indices]
                index_rows = [row for row in index_rows if row]
                stock_rows = []
                for key, member in key_to_member.items():
                    row = self._ticker_row(member.get("symbol", key.split(":", 1)[-1]), key, quotes.get(key))
                    if row and row.get("change_pct") is not None:
                        row["company_name"] = member.get("company_name", "")
                        stock_rows.append(row)
                fetched_at = dt.datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()
                stock_rows.sort(key=lambda row: row["change_pct"], reverse=True)
                self.ticker_snapshot = {
                    "indices": index_rows,
                    "gainers": stock_rows[:5],
                    "losers": list(reversed(stock_rows[-5:])),
                    "fetched_at": fetched_at,
                    "source": "kite_quote",
                }
                return self._ticker_response()
            except Exception:
                # Keep the last real snapshot with its original timestamp; never manufacture prices.
                return self._cached_ticker_response()

    def public_market_ticker(self):
        """Return only the small, aggregated quote fields intended for public display."""
        result = self.market_ticker()
        allowed_states = {"live", "closed", "stale", "unavailable"}

        def public_rows(rows, limit):
            output = []
            source = rows if isinstance(rows, list) else []
            for row in source:
                if not isinstance(row, dict):
                    continue
                last_price = number(row.get("last_price"))
                if last_price is None:
                    continue
                item = {"symbol": str(row.get("symbol") or "")[:32],
                        "label": str(row.get("label") or row.get("symbol") or "")[:48],
                        "last_price": last_price,
                        "change_pct": number(row.get("change_pct"))}
                previous_close = number(row.get("previous_close"))
                if previous_close is not None:
                    item["previous_close"] = previous_close
                if isinstance(row.get("as_of"), str):
                    item["as_of"] = row["as_of"][:48]
                output.append(item)
                if len(output) >= limit:
                    break
            return output

        indices = public_rows(result.get("indices"), 3)
        gainers = public_rows(result.get("gainers"), 5)
        losers = public_rows(result.get("losers"), 5)
        state = result.get("state") if result.get("state") in allowed_states else "unavailable"
        payload = {"state": state, "indices": indices, "gainers": gainers, "losers": losers}
        if isinstance(result.get("fetched_at"), str):
            payload["fetched_at"] = result["fetched_at"][:48]
        if isinstance(result.get("age_seconds"), int) and not isinstance(result.get("age_seconds"), bool):
            payload["age_seconds"] = max(0, result["age_seconds"])
        if not (indices or gainers or losers):
            payload["message"] = "Kite market quotes are temporarily unavailable."
        return payload

    def stock_detail(self, symbol: str, limit: int):
        run, report = self.latest_run()
        member = next((row for row in self.workspace_mapping(run) if row["symbol"] == symbol.upper()), None)
        if not member:
            raise HTTPException(404, "This stock is not in the selected universe.")
        cached = read_json(self.root / "data_cache/daily" / f"{member['symbol']}_{member['instrument_token']}.json", {})
        candles = [{"date": row[0][:10], "open": row[1], "high": row[2], "low": row[3],
                    "close": row[4], "volume": row[5]} for row in cached.get("candles", [])[-limit:]]
        quote_rows = read_json(self.root / "data_cache/terminal/quotes.json", {}).get("stocks") or {}
        raw_quote = quote_rows.get(member["symbol"])
        if raw_quote:
            quote = {key: raw_quote.get(key) for key in (
                "last_price", "previous_close", "change_pct", "volume", "as_of", "source")}
        else:
            raw_candles = cached.get("candles", [])
            last, previous = (raw_candles[-1], raw_candles[-2]) if len(raw_candles) > 1 else ((raw_candles[0], None) if raw_candles else (None, None))
            last_price = number(last[4]) if last else None
            previous_close = number(previous[4]) if previous else None
            quote = {"last_price": last_price, "previous_close": previous_close,
                     "change_pct": (last_price / previous_close - 1) * 100 if last_price and previous_close else None,
                     "volume": number(last[5]) if last else None,
                     "as_of": last[0][:10] if last else None, "source": "daily_close"}
        signal = next((public_signal(row) for row in read_csv(run / "signals_audit.csv")
                       if row.get("Stock name") == member["symbol"]), None) if run else None
        return {"symbol": member["symbol"], "company_name": member.get("company_name", ""),
                "isin": public_isin(member.get("isin")),
                "candles": candles, "signal": signal, "quote": quote}

    def stock_logo_by_symbol(self, symbol: str):
        if not re.fullmatch(r"[A-Z0-9&._-]{1,32}", symbol):
            raise HTTPException(404, "Company logo is unavailable.")
        member = next((row for row in self.mapping() if row.get("symbol") == symbol), None)
        if member is None:
            run, _ = self.latest_run()
            member = next((row for row in self.mapping(run) if row.get("symbol") == symbol), None) if run else None
        if not member or not public_isin(member.get("isin")):
            raise HTTPException(404, "Company logo is unavailable.")
        return self.stock_logo(member["isin"])

    def stock_logo_by_isin(self, isin: str):
        isin = public_isin(isin)
        if not isin:
            raise HTTPException(404, "Company logo is unavailable.")
        run, _ = self.latest_run()
        if not any(public_isin(row.get('isin')) == isin for row in self.workspace_mapping(run)):
            raise HTTPException(404, "Company logo is unavailable.")
        return self.stock_logo(isin)

    def stock_logo(self, isin: str):
        isin = public_isin(isin)
        if not isin:
            raise HTTPException(404, "Company logo is unavailable.")
        cache_dir = self.root / "data_cache/company_logos"
        logo_path = cache_dir / f"{isin}.svg"
        missing_path = cache_dir / f"{isin}.missing"
        now = time.time()
        if logo_path.is_file() and now - logo_path.stat().st_mtime < 86400:
            return Response(logo_path.read_bytes(), media_type="image/svg+xml", headers=LOGO_HEADERS)
        if missing_path.is_file() and now - missing_path.stat().st_mtime < 86400:
            raise HTTPException(404, "Company logo is unavailable.")

        base_url = "https://company-logo.shareperks.in/logo/" + isin
        request_headers = {"User-Agent": "MyAlgo/1.0", "Accept": "application/json, image/svg+xml"}
        try:
            with urllib.request.urlopen(urllib.request.Request(base_url + ".json", headers=request_headers), timeout=3) as response:
                if response.status != 200:
                    raise HTTPException(502, "Company logo service is unavailable.")
            with urllib.request.urlopen(urllib.request.Request(base_url + "/icon.svg", headers=request_headers), timeout=3) as response:
                svg = response.read(512 * 1024 + 1)
                if response.status != 200 or len(svg) > 512 * 1024 or b"<svg" not in svg[:2048].lower():
                    raise HTTPException(502, "Company logo service returned an invalid image.")
        except urllib.error.HTTPError as error:
            if error.code == 404:
                cache_dir.mkdir(parents=True, exist_ok=True)
                atomic_text(missing_path, str(now))
                raise HTTPException(404, "Company logo is unavailable.") from None
            raise HTTPException(502, "Company logo service is unavailable.") from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise HTTPException(502, "Company logo service is unavailable.") from error

        cache_dir.mkdir(parents=True, exist_ok=True)
        atomic_text(logo_path, svg.decode("utf-8", errors="replace"))
        return Response(svg, media_type="image/svg+xml", headers=LOGO_HEADERS)


def install_terminal(app):
    terminal = TerminalService(app.state.auth)
    app.state.terminal = terminal
    router = APIRouter(prefix="/api/terminal")

    @router.get("")
    def snapshot():
        return terminal.snapshot()

    @router.get("/job")
    def job():
        return {"job": terminal.current_job()}

    @router.get("/market-ticker")
    def market_ticker():
        return terminal.market_ticker()

    public_router = APIRouter(prefix="/api/public")

    @public_router.get("/market-ticker")
    def public_market_ticker():
        return terminal.public_market_ticker()

    @router.post("/refresh", status_code=202)
    def refresh(signal_days: int = Query(default=20, ge=1, le=120),
                breakeven_at_half_target: bool = Query(default=True),
                target_shift_after_first_target: bool = Query(default=False)):
        return {"job": terminal.start(signal_days, breakeven_at_half_target,
                                       target_shift_after_first_target)}

    @router.get("/stocks/{symbol}")
    def stock(symbol: str, limit: int = Query(default=90, ge=30, le=240)):
        return terminal.stock_detail(symbol, limit)

    @router.get("/company-logo/by-symbol/{symbol}")
    def company_logo_by_symbol(symbol: str):
        return terminal.stock_logo_by_symbol(symbol)

    @router.get("/company-logo/{isin}")
    def company_logo(isin: str):
        return terminal.stock_logo_by_isin(isin)

    @router.get("/export")
    def export():
        run, report = terminal.latest_run()
        if run is None:
            raise HTTPException(404, "Run the algo to create an export first.")
        rows = read_csv(run / "signals.csv")
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=["Stock name", "Entry price", "Stop loss", "Target price"], extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        return Response(stream.getvalue(), media_type="text/csv", headers={
            "Content-Disposition": 'attachment; filename="spicy-pips-selected-stocks.csv"'})

    app.include_router(router)
    app.include_router(public_router)

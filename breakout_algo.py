#!/usr/bin/env python3
"""Nifty Total Market daily breakout scanner — one file, Python 3.9+.

QUICK START (no packages to install)
    python breakout_algo.py
    python breakout_algo.py --prepare-only
    python breakout_algo.py --login-url
    python breakout_algo.py --show-settings
    python breakout_algo.py --self-test
    python breakout_algo.py --signal-days 5 --stop-mode candle --target-mode nearest

Keep credentials.rtf beside this file (api_key and api_secret). On first run,
log in to the printed Kite link, then paste the entire redirected browser URL.
A redirect-page connection error is OK if its address contains request_token.
The session is saved locally with owner-only permissions; renew it after expiry.
Historical-data access must be enabled on your Kite Connect app.

SCOPE AND REQUIREMENTS
Implements sections 1–10 of "Breakout Algo Requirements.txt" as a long-only
NSE cash-equity SIGNAL SCANNER. The user's later instruction selects Nifty
Nifty Total Market instead of the document's Nifty 200. Uses Kite Connect v3 REST
directly through Python's standard library for ALL instruments and OHLCV data.
Only index membership comes from the official Nifty Indices constituent CSV.
There are no order-placement calls. Daily-close prices are signal reference
prices; a completed candle cannot guarantee execution at that historical close.
Hourly/weekly signals and the unconfirmed support-reclaim variant are excluded.

SECTION 11: EXPLICIT, EDITABLE IMPLEMENTATION ASSUMPTIONS
* Confirm swings using 3 candles on each side; only already-confirmed swings
  are used. Horizontal support/resistance needs >=2 independent pivot tests.
  Clustered resistance uses the highest tested high; support uses the lowest
  tested low, so an entry cannot qualify while still inside its tested zone.
* Touch tolerance = max(0.20 * prior ATR14, 0.25% of price, one tick).
  Near a reference = max(0.75 * prior ATR14, 1% of price, one tick).
* Each range body <=0.60 * that day's PRIOR ATR14. At least 3 consecutive
  candles; no hard 10-candle limit. Search every length in the available
  lookback unless an optional maximum is supplied. Fit horizontal and parallel
  sloping envelopes to highs/lows; sloping height is measured vertically at the
  signal candle (constant for these parallel boundaries). Width <=4 * prior
  ATR14; slope <=0.35 * prior ATR14 per bar. Wicks need not exceed body size.
* Breakout: bullish, body >=1.20 * prior 20-bar mean body, body/full candle
  >=0.55, close in top 25%, volume >=1.50 * prior 20-bar mean volume, daily
  close gain >=0.20 * prior ATR14. NO mandatory body/range-height ratio.
* Very bullish retest: same volume/momentum/body comparison, but body fraction
  >=0.70 and close in top 20%. Does not require a fresh range breakout.
* A resistance breakout is required before an above-resistance retest. All
  subsequent closes must hold the broken level. Default retest window: 40 bars.
  Supporting trend lines map to section 6.3 just like horizontal support, with
  all setup closes above the projected line. A lone swing is contextual only;
  it becomes a support/resistance entry reference after a second test.
* Breakout stop defaults below the projected lower range boundary, buffered
  by max(0.10 * prior ATR14, one tick). --stop-mode candle instead uses exactly
  entry - 2 * (entry-candle high - low). Direct retest stop defaults to this
  same formula using the RETEST entry candle: an explicitly chosen extension
  of the still-undefined retest rule. --retest-stop range requires a local
  qualifying range and skips direct retests without one.
* Default target = entry + 1.5 * (entry - stop). Optional nearest resistance,
  nearest prior swing high, or nearest of both; if unavailable, fall back to
  1.5R and record why. Stops round down and targets round conservatively to NSE
  tick sizes. Entry remains the actual daily close.
* Latest signal per stock over the last 20 market sessions, newest date first,
  then symbol alphabetically. No invented signal-quality ranking. Past signals
  remain historical observations even if their stop/target was later touched;
  outcomes (including ambiguous same-day touches) are included in the audit.
* Ignore today's candle until 15:45 IST by default. --as-of YYYY-MM-DD may
  further restrict the end date. The cutoff is configurable for special sessions.
  Current constituents are used; this is not a survivorship-free backtest.

OUTPUTS
results/<run>/signals.csv: exactly Stock name | Entry price | Stop loss |
Target price. Sorted newest first. signals_audit.csv adds dates, setup, outcome,
and measurements. run.json records settings, coverage, and all exclusions.
data_cache/: official universe, symbol/token mapping, instrument master, and
daily Kite candles. Interrupted runs can reuse today's completed downloads.

PRIMARY API REFERENCES
https://kite.trade/docs/connect/v3/user/
https://kite.trade/docs/connect/v3/market-quotes/
https://kite.trade/docs/connect/v3/historical/
https://kite.trade/docs/connect/v3/exceptions/
https://www.niftyindices.com/indices/equity/broad-based-indices/nifty-total-market
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import datetime as dt
import decimal
import getpass
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import statistics
import sys
import tempfile
import time
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen
import webbrowser

from trade_management import BREAKEVEN_RULE_VERSION, halfway_trigger, managed_bar


BASE = Path(__file__).resolve().parent
IST = dt.timezone(dt.timedelta(hours=5, minutes=30), name="IST")
API_ROOT = "https://api.kite.trade"
UNIVERSE_NAME = "Nifty Total Market"
UNIVERSE_SIZE = 750
UNIVERSE_URL = ("https://www.niftyindices.com/IndexConstituent/"
                "ind_niftytotalmarket_list.csv")
OUTPUT_COLUMNS = ["Stock name", "Entry price", "Stop loss", "Target price"]
SENSITIVE_VALUES: set[str] = set()
VERSION = "1.0.0"


class AlgoError(Exception):
    """A readable, expected failure."""


class LoginRequired(AlgoError):
    pass


class KiteError(AlgoError):
    def __init__(self, message: str, status: int = 0, error_type: str = ""):
        super().__init__(message)
        self.status = status
        self.error_type = error_type


def safe_message(value: object) -> str:
    message = str(value)
    for secret in sorted(SENSITIVE_VALUES, key=len, reverse=True):
        if secret:
            message = message.replace(secret, "[hidden]")
    return message


def now_ist() -> dt.datetime:
    return dt.datetime.now(IST)


def atomic_text(path: Path, content: str, private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="." + path.name, dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(content)
        os.chmod(temporary, 0o600 if private else 0o644)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_json(path: Path, value: object, private: bool = False) -> None:
    atomic_text(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n", private)


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    atomic_text(path, buffer.getvalue())


def rtf_to_text(text: str) -> str:
    """Decode ordinary TextEdit/Word RTF without external programs/packages."""
    tokens = re.finditer(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|"
                         r"\\([^a-zA-Z])|([{}])|([^\\{}]+)", text)
    skip, uc, fallback = False, 1, 0
    stack: list[tuple[bool, int]] = []
    out: list[str] = []
    destinations = {"fonttbl", "colortbl", "stylesheet", "info", "pict",
                    "object", "header", "footer", "generator", "fldinst"}
    for token in tokens:
        word, argument, hexbyte, symbol, brace, plain = token.groups()
        if brace == "{":
            stack.append((skip, uc))
        elif brace == "}":
            if stack:
                skip, uc = stack.pop()
        elif word:
            if word in destinations:
                skip = True
            elif word == "uc":
                uc = int(argument or "1")
            elif word == "u" and not skip:
                out.append(chr(int(argument or "0") % 65536))
                fallback = uc
            elif word in {"par", "line", "tab"} and not skip:
                out.append("\t" if word == "tab" else "\n")
        elif symbol == "*":
            skip = True
        elif not skip:
            value = (bytes.fromhex(hexbyte).decode("cp1252") if hexbyte else
                     (symbol if symbol in {"\\", "{", "}"} else
                      "\n" if symbol in {"\n", "\r"} else
                      " " if symbol == "~" else "") if symbol else
                     (plain or "").replace("\r", "").replace("\n", ""))
            if fallback:
                consumed = min(fallback, len(value))
                value, fallback = value[consumed:], fallback - consumed
            out.append(value)
    return "".join(out)


def read_credentials(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise AlgoError(f"Credentials file not found: {path}")
    text = path.read_text(encoding="utf-8-sig")
    if text.lstrip().startswith("{\\rtf"):
        text = rtf_to_text(text)
    if text.lstrip().startswith("{"):
        try:
            raw = json.loads(text)
        except ValueError as exc:
            raise AlgoError("Credentials JSON is invalid.") from exc
        if not isinstance(raw, dict):
            raise AlgoError("Credentials JSON must be an object.")
        values = {str(k).lower(): str(v).strip() for k, v in raw.items()}
    else:
        pattern = (r"(?im)^\s*(?:export\s+)?[\"']?"
                   r"(?:(?:kite|zerodha)[ _-]*)?"
                   r"(api[ _-]*key|api[ _-]*secret|access[ _-]*token)"
                   r"[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9]+)")
        values: dict[str, str] = {}
        for label, value in re.findall(pattern, text):
            label = re.sub(r"[ -]+", "_", label.lower())
            if label in values and values[label] != value:
                raise AlgoError(f"More than one {label} found in credentials.")
            values[label] = value
    for label in ("api_key", "api_secret"):
        if not re.fullmatch(r"[A-Za-z0-9]+", values.get(label, "")):
            raise AlgoError(f"Missing or invalid {label} in {path.name}.")
    for label in ("api_key", "api_secret", "access_token"):
        if values.get(label):
            SENSITIVE_VALUES.add(values[label])
    return values


def http_bytes(url: str, headers: dict, body: Optional[bytes] = None) -> bytes:
    request = Request(url, data=body, headers=headers)
    with urlopen(request, timeout=30) as response:
        data = response.read()
        if response.headers.get("Content-Encoding", "").lower() == "gzip":
            data = gzip.decompress(data)
        return data


class KiteConnect:
    """Small Kite Connect v3 REST client; no third-party data/dependencies."""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.access_token = ""
        self.last_request = 0.0

    def login_url(self) -> str:
        return "https://kite.zerodha.com/connect/login?" + urlencode(
            {"v": "3", "api_key": self.api_key})

    def request(self, path: str, params: Optional[dict] = None,
                post: bool = False, raw: bool = False):
        url = API_ROOT + path
        encoded = urlencode(params or {}).encode("ascii")
        if not post and encoded:
            url += "?" + encoded.decode("ascii")
        headers = {"X-Kite-Version": "3", "User-Agent": "MyAlgo/" + VERSION,
                   "Accept": "text/csv" if raw else "application/json"}
        if self.access_token:
            headers["Authorization"] = f"token {self.api_key}:{self.access_token}"
        if post:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        for attempt in range(4):
            # Conservative global 2.5 requests/s, below the historical 3/s limit.
            time.sleep(max(0.0, 0.4 - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            try:
                content = http_bytes(url, headers, encoded if post else None)
                if raw:
                    return content.decode("utf-8-sig")
                payload = json.loads(content)
                if not isinstance(payload, dict):
                    raise AlgoError("Kite returned an unexpected JSON response.")
                if payload.get("status") != "success":
                    raise KiteError(payload.get("message", "Kite request failed."),
                                    error_type=payload.get("error_type", ""))
                return payload["data"]
            except HTTPError as exc:
                try:
                    payload = json.loads(exc.read())
                except (ValueError, OSError):
                    payload = {}
                error_type = payload.get("error_type", "")
                if error_type == "TokenException":
                    raise LoginRequired("Kite session expired. Run again and log in.") from None
                if exc.code in {429, 500, 502, 503, 504} and not post and attempt < 3:
                    time.sleep(2 ** attempt)
                    continue
                message = payload.get("message", f"Kite returned HTTP {exc.code}.")
                if exc.code == 403:
                    message += " Check your Kite app's historical-data permissions/subscription."
                raise KiteError(safe_message(message), exc.code, error_type) from None
            except (URLError, TimeoutError, OSError) as exc:
                if not post and attempt < 3:
                    time.sleep(2 ** attempt)
                    continue
                raise AlgoError("Cannot reach Kite Connect. Check your internet connection. "
                                + safe_message(exc)) from None
            except (ValueError, KeyError) as exc:
                raise AlgoError("Kite returned an unexpected response.") from exc


def request_token_from(value: str) -> str:
    value = value.strip()
    if "request_token=" in value:
        query = parse_qs(urlsplit(value).query)
        if query.get("status", ["success"])[0] != "success":
            raise AlgoError("The pasted Kite login redirect reports a failed login.")
        value = query.get("request_token", [""])[0]
    if not re.fullmatch(r"[A-Za-z0-9]+", value):
        raise AlgoError("Paste the full redirected URL or the request_token value.")
    SENSITIVE_VALUES.add(value)
    return value


def authenticate(kite: KiteConnect, credentials: dict, args) -> None:
    session_path = args.session_file
    key_id = hashlib.sha256(kite.api_key.encode()).hexdigest()
    token = credentials.get("access_token", "")
    if session_path.exists():
        try:
            saved = json.loads(session_path.read_text())
            if saved.get("api_key_id") == key_id:
                expiry = dt.datetime.fromisoformat(saved["expires_at"])
                if now_ist() < expiry:
                    token = saved["access_token"]
        except (ValueError, KeyError, TypeError):
            pass
    if token and not args.request_token:
        SENSITIVE_VALUES.add(token)
        kite.access_token = token
        try:
            kite.request("/user/profile")
            print("Kite session verified.")
            return
        except LoginRequired:
            kite.access_token = ""
    print("\nKite login link:\n" + kite.login_url())
    request_token = args.request_token
    if not request_token:
        if args.non_interactive or not sys.stdin.isatty():
            raise LoginRequired("Daily history needs a fresh Kite login. Run this file in "
                                "Terminal, log in, and paste the redirected URL when prompted.")
        if not args.no_browser:
            webbrowser.open(kite.login_url())
        print("After login, copy the FULL URL from the browser's address bar.")
        request_token = getpass.getpass("Paste redirected URL (hidden), then press Enter: ")
    request_token = request_token_from(request_token)
    checksum = hashlib.sha256((kite.api_key + request_token +
                               credentials["api_secret"]).encode()).hexdigest()
    SENSITIVE_VALUES.add(checksum)
    session = kite.request("/session/token", {"api_key": kite.api_key,
                           "request_token": request_token, "checksum": checksum}, post=True)
    kite.access_token = session["access_token"]
    SENSITIVE_VALUES.add(kite.access_token)
    current = now_ist()
    expiry = current.replace(hour=6, minute=0, second=0, microsecond=0)
    if expiry <= current:
        expiry += dt.timedelta(days=1)
    write_json(session_path, {"api_key_id": key_id,
                             "access_token": kite.access_token,
                             "created_at": current.isoformat(),
                             "expires_at": expiry.isoformat()}, private=True)
    print("Login complete. Session saved locally.")


def parse_universe(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames or not {"Symbol", "Company Name"}.issubset(reader.fieldnames):
        raise AlgoError("The constituent download is not a valid Nifty constituent CSV.")
    members = []
    seen: set[str] = set()
    for row in reader:
        symbol = row.get("Symbol", "").strip().upper()
        if not symbol:
            continue
        if not re.fullmatch(r"[A-Z0-9&_.-]+", symbol) or symbol in seen:
            raise AlgoError("The constituent CSV contains an invalid/duplicate symbol.")
        series = row.get("Series", "EQ").strip().upper()
        # The current official universe can include cash-market REIT units.
        # NSE's Series and Kite's instrument_type are different classifications.
        if series not in {"EQ", "BE", "BZ", "RR", "RT", "IV", "ID"}:
            raise AlgoError(f"Unexpected constituent trading series: {symbol}/{series}")
        seen.add(symbol)
        members.append({"symbol": symbol, "company_name": row["Company Name"].strip(),
                        "series": series, "isin": row.get("ISIN Code", "").strip()})
    if not UNIVERSE_SIZE <= len(members) <= UNIVERSE_SIZE + 20:
        raise AlgoError(f"Expected approximately 750 Nifty Total Market constituents, found {len(members)}. "
                        "Check the official CSV; no substitute universe will be used.")
    return sorted(members, key=lambda member: member["symbol"])


def download_universe(cache: Path, local_file: Optional[Path] = None,
                      refresh: bool = False) -> tuple[list, dict]:
    today = now_ist().date().isoformat()
    cached_path = cache / f"nifty_total_market_{today}.csv"
    if local_file:
        text = local_file.read_text(encoding="utf-8-sig")
        source = str(local_file.resolve())
    elif cached_path.exists() and not refresh:
        text = cached_path.read_text(encoding="utf-8-sig")
        source = UNIVERSE_URL
    else:
        print("Downloading official Nifty Total Market constituents...")
        headers = {"User-Agent": "Mozilla/5.0", "Accept": "text/csv,*/*",
                   "Referer": "https://www.niftyindices.com/"}
        for attempt in range(3):
            try:
                text = http_bytes(UNIVERSE_URL, headers).decode("utf-8-sig")
                break
            except (HTTPError, URLError, TimeoutError, OSError) as exc:
                if attempt == 2:
                    raise AlgoError("Could not download the official constituent list. "
                                    "Try again, or download its CSV and pass --universe-file PATH. "
                                    + safe_message(exc)) from None
                time.sleep(2 ** attempt)
        source = UNIVERSE_URL
    members = parse_universe(text)
    if not local_file:
        atomic_text(cached_path, text)
    metadata = {"index": UNIVERSE_NAME, "source": source,
                "retrieval_date": today, "constituents": len(members),
                "sha256": hashlib.sha256(text.encode()).hexdigest(),
                "historical_membership": False}
    return members, metadata


def parse_instruments(text: str) -> dict[str, dict]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    required = {"tradingsymbol", "instrument_token", "exchange", "segment",
                "instrument_type", "tick_size"}
    if not required.issubset(reader.fieldnames or []):
        raise AlgoError("Kite returned an invalid NSE instrument master.")
    instruments: dict[str, dict] = {}
    for row in reader:
        if row["exchange"] != "NSE" or row["segment"] != "NSE" or row["instrument_type"] != "EQ":
            continue
        symbol = row["tradingsymbol"]
        if symbol in instruments:
            raise AlgoError(f"Ambiguous NSE cash instrument for {symbol}.")
        try:
            token, tick = int(row["instrument_token"]), float(row["tick_size"])
        except (ValueError, TypeError):
            raise AlgoError(f"Invalid instrument token/tick size for {symbol}.") from None
        if token <= 0 or not math.isfinite(tick) or tick <= 0:
            raise AlgoError(f"Invalid instrument token/tick size for {symbol}.")
        instruments[symbol] = {"instrument_token": token, "tick_size": tick}
    if not instruments:
        raise AlgoError("No NSE cash equities found in Kite instrument master.")
    return instruments


def prepare_universe(kite: KiteConnect, args) -> tuple[list[dict], dict, list[dict]]:
    cache = args.cache_dir
    cache.mkdir(parents=True, exist_ok=True)
    members, metadata = download_universe(cache, args.universe_file, args.refresh)
    master = cache / f"kite_NSE_{now_ist().date().isoformat()}.csv"
    if master.exists() and not args.refresh:
        text = master.read_text(encoding="utf-8-sig")
    else:
        print("Downloading Kite's NSE instrument master...")
        # Kite's instrument dump is publicly readable; no market-data login yet.
        text = kite.request("/instruments/NSE", raw=True)
    instruments = parse_instruments(text)
    atomic_text(master, text)
    mapped, missing = [], []
    for member in members:
        exact = member["symbol"]
        series_symbol = exact + "-" + member["series"]
        kite_symbol = exact if exact in instruments else series_symbol
        if kite_symbol in instruments:
            mapped.append({**member, "kite_symbol": kite_symbol, **instruments[kite_symbol]})
        else:
            missing.append({**member, "reason": "No exact NSE/EQ symbol in Kite master"})
    columns = ["symbol", "company_name", "series", "kite_symbol", "isin", "instrument_token", "tick_size"]
    write_csv(cache / "universe_mapping.csv", columns, mapped)
    write_csv(cache / "unmapped_symbols.csv", ["symbol", "company_name", "reason"], missing)
    metadata.update({"mapped": len(mapped), "unmapped": missing,
                     "instrument_source": API_ROOT + "/instruments/NSE"})
    write_json(cache / "universe_metadata.json", metadata)
    print(f"Universe: {len(members)} constituents; {len(mapped)} mapped to NSE cash tokens.")
    if missing and not args.allow_partial:
        raise AlgoError(f"{len(missing)} symbols could not be mapped. See "
                        f"{cache / 'unmapped_symbols.csv'}. Fix the mapping source or "
                        "use --allow-partial to explicitly accept incomplete coverage.")
    return mapped, metadata, missing


@dataclasses.dataclass(frozen=True)
class Candle:
    date: dt.date
    open: float
    high: float
    low: float
    close: float
    volume: float

    @property
    def body(self) -> float:
        return abs(self.close - self.open)

    @property
    def size(self) -> float:
        return self.high - self.low


def candles_from_rows(rows: list, start: dt.date, end: dt.date) -> list[Candle]:
    by_date: dict[dt.date, Candle] = {}
    for row in rows:
        if not isinstance(row, list) or len(row) < 6:
            raise AlgoError("Malformed daily candle returned by Kite.")
        try:
            date = dt.date.fromisoformat(str(row[0])[:10])
            o, h, l, c, v = map(float, row[1:6])
        except (ValueError, TypeError) as exc:
            raise AlgoError("Invalid date/price in Kite candle data.") from exc
        if not all(math.isfinite(x) for x in (o, h, l, c, v)) or min(o, h, l, c) <= 0 or v < 0:
            raise AlgoError("Kite returned a non-positive/non-finite price or invalid volume.")
        if h < max(o, c, l) or l > min(o, c, h):
            raise AlgoError("Kite candle has inconsistent OHLC prices.")
        if start <= date <= end:
            candle = Candle(date, o, h, l, c, v)
            if date in by_date and by_date[date] != candle:
                raise AlgoError(f"Conflicting duplicate Kite daily candle: {date}")
            by_date[date] = candle
    return [by_date[date] for date in sorted(by_date)]


def completed_date(as_of: Optional[dt.date], close_time: dt.time,
                   current: Optional[dt.datetime] = None) -> dt.date:
    current = (current or now_ist()).astimezone(IST)
    last = current.date()
    if current.time().replace(tzinfo=None) < close_time:
        last -= dt.timedelta(days=1)
    if as_of and as_of > current.date():
        raise AlgoError("--as-of cannot be in the future.")
    return min(last, as_of) if as_of else last


def fetch_history(kite: KiteConnect, instrument: dict, start: dt.date,
                  end: dt.date, args) -> tuple[list[Candle], bool]:
    symbol, token = instrument["symbol"], instrument["instrument_token"]
    path = args.cache_dir / "daily" / f"{symbol}_{token}.json"
    today = now_ist().date().isoformat()
    if path.exists() and not args.refresh:
        try:
            cached = json.loads(path.read_text())
            if (cached.get("source") == "Kite Connect" and cached.get("symbol") == symbol
                    and cached.get("instrument_token") == token
                    and cached.get("fetched_on") == today
                    and cached.get("from") == start.isoformat()
                    and cached.get("to") == end.isoformat()):
                candles = candles_from_rows(cached["candles"], start, end)
                if candles:
                    return candles, True
        except (ValueError, KeyError, TypeError, AlgoError):
            pass  # Refetch corrupt or incompatible cache; never invent candles.
    rows = []
    cursor = start
    while cursor <= end:
        # Small, non-overlapping calendar chunks avoid per-request history limits.
        chunk_end = min(end, cursor + dt.timedelta(days=364))
        data = kite.request(f"/instruments/historical/{token}/day", {
            "from": cursor.isoformat() + " 00:00:00",
            "to": chunk_end.isoformat() + " 23:59:59", "continuous": 0, "oi": 0})
        if not isinstance(data, dict) or not isinstance(data.get("candles"), list):
            raise AlgoError("Kite returned an invalid historical-data response.")
        rows.extend(data["candles"])
        cursor = chunk_end + dt.timedelta(days=1)
    candles = candles_from_rows(rows, start, end)
    if not candles:
        raise AlgoError(f"No daily history returned for {symbol} in the requested dates.")
    write_json(path, {"source": "Kite Connect", "symbol": symbol,
                      "instrument_token": token, "fetched_on": today,
                      "from": start.isoformat(), "to": end.isoformat(),
                      "candles": [[c.date.isoformat(), c.open, c.high, c.low,
                                   c.close, c.volume] for c in candles]})
    return candles, False


@dataclasses.dataclass
class StrategyConfig:
    swing_bars: int = 3
    reference_lookback: int = 180
    min_touch_gap: int = 3
    trend_anchors: int = 12
    atr_period: int = 14
    comparison_period: int = 20
    touch_atr: float = 0.20
    touch_pct: float = 0.0025
    near_atr: float = 0.75
    near_pct: float = 0.01
    short_body_atr: float = 0.60
    min_range_bars: int = 3
    max_range_bars: int = 0  # 0 = no fixed maximum within available lookback.
    max_range_height_atr: float = 4.0
    max_slope_atr: float = 0.35
    volume_multiple: float = 1.50
    body_multiple: float = 1.20
    breakout_body_fraction: float = 0.55
    breakout_close_position: float = 0.75
    retest_body_fraction: float = 0.70
    retest_close_position: float = 0.80
    momentum_atr: float = 0.20
    retest_window: int = 40
    stop_buffer_atr: float = 0.10
    stop_mode: str = "range"
    retest_stop: str = "entry-candle"
    target_mode: str = "rr"
    reward_risk: float = 1.50
    breakeven_at_half_target: bool = True
    target_shift_after_first_target: bool = False

    def validate(self) -> None:
        if type(self.breakeven_at_half_target) is not bool:
            raise AlgoError("breakeven_at_half_target must be true or false.")
        if type(self.target_shift_after_first_target) is not bool:
            raise AlgoError("target_shift_after_first_target must be true or false.")
        for field in dataclasses.fields(self):
            value = getattr(self, field.name)
            if isinstance(value, (int, float)) and (not math.isfinite(value) or value < 0):
                raise AlgoError(f"Setting {field.name} must be finite and non-negative.")
        for key in ("swing_bars", "min_touch_gap", "trend_anchors", "atr_period",
                    "comparison_period", "reference_lookback", "retest_window"):
            if getattr(self, key) < 1:
                raise AlgoError(f"Setting {key} must be at least 1.")
        if self.min_range_bars < 3:
            raise AlgoError("A qualifying range must contain at least three candles.")
        if self.max_range_bars and self.max_range_bars < self.min_range_bars:
            raise AlgoError("max_range_bars must be zero or >= min_range_bars.")
        for key in ("breakout_body_fraction", "breakout_close_position",
                    "retest_body_fraction", "retest_close_position"):
            if not 0 < getattr(self, key) <= 1:
                raise AlgoError(f"Setting {key} must be in (0, 1].")
        if self.reward_risk <= 0 or self.max_range_height_atr <= 0:
            raise AlgoError("reward_risk and max_range_height_atr must be positive.")
        if self.stop_mode not in {"range", "candle"}:
            raise AlgoError("stop_mode must be range or candle.")
        if self.retest_stop not in {"entry-candle", "range"}:
            raise AlgoError("retest_stop must be entry-candle or range.")
        if self.target_mode not in {"rr", "resistance", "swing-high", "nearest"}:
            raise AlgoError("Invalid target_mode.")


@dataclasses.dataclass(frozen=True)
class Level:
    side: str
    intercept: float
    slope: float
    tests: tuple[int, ...]
    confirmed_at: int

    def at(self, index: int) -> float:
        return self.intercept + self.slope * index

    @property
    def kind(self) -> str:
        return self.side + (" trend line" if self.slope else "")


@dataclasses.dataclass(frozen=True)
class Formation:
    start: int
    end: int  # Exclusive; never includes the entry candle.
    upper: float
    lower: float
    slope: float

    def top(self, index: int) -> float:
        return self.upper + self.slope * index

    def bottom(self, index: int) -> float:
        return self.lower + self.slope * index

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclasses.dataclass(frozen=True)
class Setup:
    scenario: str
    reference: Level
    formation: Optional[Formation]
    broken_at: Optional[int] = None


def rolling_prior(values: list[float], period: int) -> list[Optional[float]]:
    """At index i, mean of values[i-period:i], strictly excluding i."""
    result: list[Optional[float]] = [None] * len(values)
    total = 0.0
    for i, value in enumerate(values):
        if i >= period:
            result[i] = total / period
            total -= values[i - period]
        total += value
    return result


def confirmed_pivots(bars: list[Candle], end: int,
                     cfg: StrategyConfig) -> tuple[list[tuple], list[tuple]]:
    highs, lows = [], []
    width = cfg.swing_bars
    for i in range(max(width, end - cfg.reference_lookback), end - width):
        left, right = bars[i - width:i], bars[i + 1:i + width + 1]
        if bars[i].high > max(c.high for c in left) and bars[i].high >= max(c.high for c in right):
            highs.append((i, bars[i].high))
        if bars[i].low < min(c.low for c in left) and bars[i].low <= min(c.low for c in right):
            lows.append((i, bars[i].low))
    return highs, lows


def make_levels(bars: list[Candle], end: int, atr: float,
                tolerance: float, cfg: StrategyConfig) -> list[Level]:
    highs, lows = confirmed_pivots(bars, end, cfg)
    levels = []
    for side, points in (("resistance", highs), ("support", lows)):
        groups: list[list[tuple]] = []
        for point in sorted(points, key=lambda item: item[1]):
            if groups:
                candidate = groups[-1] + [point]
                mean = statistics.mean(p[1] for p in candidate)
                if all(abs(p[1] - mean) <= tolerance for p in candidate):
                    groups[-1].append(point)
                    continue
            groups.append([point])
        for group in groups:
            independent = []
            for point in sorted(group):
                if not independent or point[0] - independent[-1][0] >= cfg.min_touch_gap:
                    independent.append(point)
            if len(independent) >= 2:
                # Retain earlier confirmed versions: a later retest must not
                # erase the resistance that was known before its breakout.
                for count in range(2, len(independent) + 1):
                    prefix = independent[:count]
                    indices = tuple(point[0] for point in prefix)
                    boundary = (max if side == "resistance" else min)(p[1] for p in prefix)
                    levels.append(Level(side, boundary,
                                        0.0, indices, indices[-1] + cfg.swing_bars))
        anchors = points[-cfg.trend_anchors:]
        for pos, (x1, y1) in enumerate(anchors):
            for x2, y2 in anchors[pos + 1:]:
                if x2 - x1 < cfg.min_touch_gap:
                    continue
                slope = (y2 - y1) / (x2 - x1)
                if abs(slope) < 1e-10 or abs(slope) > cfg.max_slope_atr * atr:
                    continue
                levels.append(Level(side, y1 - slope * x1, slope,
                                    (x1, x2), x2 + cfg.swing_bars))
    return levels


class Strategy:
    def __init__(self, bars: list[Candle], tick: float, cfg: StrategyConfig):
        self.bars, self.tick, self.cfg = bars, tick, cfg
        true_ranges = [max(c.size, abs(c.high - bars[i - 1].close),
                           abs(c.low - bars[i - 1].close)) if i else c.size
                       for i, c in enumerate(bars)]
        self.atrs = rolling_prior(true_ranges, cfg.atr_period)
        self.volumes = rolling_prior([c.volume for c in bars], cfg.comparison_period)
        self.bodies = rolling_prior([c.body for c in bars], cfg.comparison_period)

    def tolerance(self, index: int) -> float:
        return max(self.cfg.touch_atr * (self.atrs[index] or 0),
                   self.cfg.touch_pct * self.bars[index - 1].close, self.tick)

    def strong(self, i: int, retest: bool = False) -> bool:
        c, cfg = self.bars[i], self.cfg
        atr, volume, body = self.atrs[i], self.volumes[i], self.bodies[i]
        if not atr or not volume or body is None or c.size <= 0 or c.close <= c.open:
            return False
        fraction = cfg.retest_body_fraction if retest else cfg.breakout_body_fraction
        position = cfg.retest_close_position if retest else cfg.breakout_close_position
        return (c.body / c.size >= fraction and (c.close - c.low) / c.size >= position
                and c.body >= cfg.body_multiple * body
                and c.volume >= cfg.volume_multiple * volume
                and c.close - self.bars[i - 1].close >= cfg.momentum_atr * atr)

    def formations(self, i: int) -> list[Formation]:
        cfg, bars = self.cfg, self.bars
        atr = self.atrs[i]
        if not atr:
            return []
        earliest = max(cfg.atr_period, i - cfg.reference_lookback)
        if cfg.max_range_bars:
            earliest = max(earliest, i - cfg.max_range_bars)
        start = i
        while start > earliest:
            j = start - 1
            if not self.atrs[j] or bars[j].body > cfg.short_body_atr * self.atrs[j]:
                break
            start = j
        result = []
        # Descending lengths give longer, established formations deterministic priority.
        for begin in range(start, i - cfg.min_range_bars + 1):
            n = i - begin
            closes = [c.close for c in bars[begin:i]]
            center = (n - 1) / 2
            mean = statistics.mean(closes)
            denominator = sum((x - center) ** 2 for x in range(n))
            slope = sum((x - center) * (value - mean)
                        for x, value in enumerate(closes)) / denominator
            slopes = [0.0]
            if abs(slope) > 1e-8 and abs(slope) <= cfg.max_slope_atr * atr:
                slopes.append(slope)
            for slope in slopes:
                upper = max(bars[j].high - slope * j for j in range(begin, i))
                lower = min(bars[j].low - slope * j for j in range(begin, i))
                if self.tick <= upper - lower <= cfg.max_range_height_atr * atr:
                    if lower + slope * i > 0:
                        result.append(Formation(begin, i, upper, lower, slope))
        return result

    def active(self, level: Level, end: int, tolerance: float) -> bool:
        for j in range(level.tests[0], end):
            delta = self.bars[j].close - level.at(j)
            if (level.side == "resistance" and delta > tolerance or
                    level.side == "support" and delta < -tolerance):
                return False
        return True

    def prior_break(self, level: Level, before: int, i: int,
                    tolerance: float) -> Optional[int]:
        # Reference must already be confirmed before its first breakout.
        for j in range(level.confirmed_at + 1, before):
            if (self.bars[j].close > level.at(j) + tolerance
                    and self.bars[j - 1].close <= level.at(j - 1) + tolerance
                    and self.active(level, j, tolerance)):
                if i - j > self.cfg.retest_window:
                    return None
                if all(self.bars[k].close >= level.at(k) - self.tick * 1e-6
                       for k in range(j, i)):
                    return j
                return None  # A lost former resistance is not a supported reclaim.
        return None

    def setups(self, i: int) -> list[Setup]:
        cfg, bars, c = self.cfg, self.bars, self.bars[i]
        if not self.strong(i) and not self.strong(i, retest=True):
            return []
        atr, tolerance = self.atrs[i], self.tolerance(i)
        assert atr is not None
        near = max(cfg.near_atr * atr, cfg.near_pct * bars[i - 1].close, self.tick)
        epsilon = self.tick * 1e-6
        formations = self.formations(i)
        levels_by_end: dict[int, list[Level]] = {}

        def levels_at(end: int) -> list[Level]:
            if end not in levels_by_end:
                levels_by_end[end] = make_levels(bars, end, atr, tolerance, cfg)
            return levels_by_end[end]

        candidates: list[Setup] = []
        if self.strong(i):
            for formation in formations:
                if c.close <= formation.top(i) + epsilon:
                    continue  # Entry candle must break the LOCAL range too.
                # Tests may occur during the range, provided the pivots are
                # confirmed before the entry candle. Never use the entry bar
                # itself to confirm a swing or establish its own reference.
                levels = levels_at(i)
                resistances = [level for level in levels if level.side == "resistance"]
                overhead = [level for level in resistances
                            if self.active(level, i, tolerance)
                            and all(bars[j].close <= level.at(j) + epsilon
                                    for j in range(formation.start, i))
                            and min(abs(bars[j].high - level.at(j))
                                    for j in range(formation.start, i)) <= near]
                if overhead:
                    # A nearby horizontal resistance takes precedence over a minor
                    # channel break. Never replace it with an easier trend-line break.
                    horizontal = [level for level in overhead if not level.slope]
                    designated = min(horizontal or overhead,
                                     key=lambda level: abs(level.at(i - 1) - bars[i - 1].close))
                    if c.close > designated.at(i) + epsilon:
                        candidates.append(Setup("6.1 resistance breakout", designated, formation))
                for level in resistances:
                    broken = self.prior_break(level, formation.start, i, tolerance)
                    if broken is not None and c.close > level.at(i):
                        candidates.append(Setup("6.2 above-resistance range breakout",
                                                level, formation, broken))
                supports = [level for level in levels if level.side == "support"
                            and self.active(level, i, tolerance)
                            and all(bars[j].close >= level.at(j) - epsilon
                                    for j in range(formation.start, i))
                            and min(abs(bars[j].low - level.at(j))
                                    for j in range(formation.start, i)) <= near]
                if supports:
                    reference = min(supports, key=lambda level: abs(bars[i - 1].close - level.at(i - 1)))
                    candidates.append(Setup("6.3 support range breakout", reference, formation))
        if self.strong(i, retest=True):
            for level in levels_at(i):
                if level.side != "resistance":
                    continue
                broken = self.prior_break(level, i, i, tolerance)
                if (broken is None or c.close <= level.at(i)
                        or abs(c.low - level.at(i)) > tolerance):
                    continue
                local = next((f for f in formations
                              if f.start > broken and all(bars[j].close >= level.at(j) - epsilon
                                                         for j in range(f.start, i))), None)
                if cfg.retest_stop == "range" and local is None:
                    continue
                candidates.append(Setup("6.2 bullish retest", level, local, broken))
        priority = {"6.1 resistance breakout": 0,
                    "6.2 above-resistance range breakout": 1,
                    "6.3 support range breakout": 2, "6.2 bullish retest": 3}
        return sorted(candidates, key=lambda s: (priority[s.scenario],
                      -(s.formation.length if s.formation else 0),
                      -s.reference.tests[-1], abs(c.close - s.reference.at(i))))


def round_tick(value: float, tick: float, upwards: bool = False) -> float:
    number, step = decimal.Decimal(str(value)), decimal.Decimal(str(tick))
    rounding = decimal.ROUND_CEILING if upwards else decimal.ROUND_FLOOR
    return float((number / step).to_integral_value(rounding=rounding) * step)


def observe_managed_signal(bars, i, stop, target, *, tick=0.01, enabled=True,
                           target_shift_enabled=False, extension_target=None):
    entry = bars[i].close
    trigger = halfway_trigger(entry, target, tick) if enabled else None
    tracking = {"initial_stop_loss": stop, "effective_stop_loss": stop,
                "breakeven_enabled": enabled, "breakeven_trigger_price": trigger,
                "breakeven_activated": False, "breakeven_activated_date": "",
                "breakeven_activation_at_open": False, "management_ambiguous": False,
                "initial_target_price": target, "effective_target_price": target,
                "target_shift_enabled": target_shift_enabled,
                "target_shift_activated": False, "target_shift_activated_date": "",
                "original_target_stop_activated": False,
                "management_rule_version": BREAKEVEN_RULE_VERSION}
    for candle in bars[i + 1:]:
        if candle.volume <= 0:
            continue
        outcome = managed_bar(candle, entry, stop, target, trigger,
                              armed=tracking["breakeven_activated"], policy="stop_first",
                              extension_target=extension_target if target_shift_enabled else None,
                              target_shift_armed=tracking["target_shift_activated"],
                              original_target_reached=tracking.get('original_target_exit_activated', False))
        tracking["effective_stop_loss"] = outcome["effective_stop_loss"]
        tracking["management_ambiguous"] |= outcome["ambiguous"]
        tracking["effective_target_price"] = outcome["effective_target"]
        tracking["original_target_stop_activated"] = outcome["original_target_stop_activated"]
        tracking["original_target_exit_activated"] = outcome["original_target_exit_activated"]
        tracking['target_shift_trigger_price'] = outcome['target_shift_trigger_price']
        if outcome["activated_now"]:
            tracking.update(breakeven_activated=True,
                            breakeven_activated_date=candle.date.isoformat(),
                            breakeven_activation_at_open=outcome["activation_at_open"])
        if outcome["target_shift_activated_now"]:
            tracking.update(target_shift_activated=True,
                            target_shift_activated_date=candle.date.isoformat())
        if outcome["exit_reason"]:
            reason = outcome["exit_reason"]
            if reason in {"original_target_return", "original_target_return_gap"}:
                description = "original target return exit after extension"
            elif reason.startswith("ambiguous_original_target"):
                description = "ambiguous: original target protective stop or extended target order"
            elif reason == "original_target_stop":
                description = "original target protective stop touched after extension"
            elif reason == "original_target_gap":
                description = "original target protective stop crossed at open after extension"
            elif reason.startswith("ambiguous_extended_target"):
                description = "ambiguous: daily order of target extension and price reversal"
            elif reason.startswith("ambiguous_"):
                description = "ambiguous: daily order of stop, halfway trigger, or target touches"
            elif reason == "breakeven_stop":
                description = "breakeven stop touched"
            elif reason == "breakeven_gap":
                description = "breakeven stop crossed at open"
            elif reason in {"extended_target", "extended_target_gap", "ambiguous_extended_target", "ambiguous_extended_target_gap"}:
                description = "extended target reached"
            else:
                description = {"stop_gap": "stop crossed at open", "target_gap": "target crossed at open",
                               "stop": "stop touched", "target": "target touched"}.get(reason, reason.replace("_", " "))
            tracking.update(observed_outcome=description, outcome_date=candle.date.isoformat())
            return tracking
    tracking.update(observed_outcome="neither touched in subsequent downloaded candles", outcome_date="")
    return tracking


def observed_outcome(bars: list[Candle], i: int, stop: float, target: float) -> tuple[str, str]:
    tracking = observe_managed_signal(bars, i, stop, target)
    return tracking["observed_outcome"], tracking["outcome_date"]


def make_signal(engine: Strategy, instrument: dict, i: int, setup: Setup,
                *, include_outcome: bool = True) -> Optional[dict]:
    cfg, bars = engine.cfg, engine.bars
    c, tick, formation = bars[i], engine.tick, setup.formation
    atr = engine.atrs[i]
    assert atr is not None
    retest = setup.scenario == "6.2 bullish retest"
    candle_stop = cfg.retest_stop == "entry-candle" if retest else cfg.stop_mode == "candle"
    if candle_stop:
        raw_stop = c.close - 2 * c.size
        stop_source = "2 x full " + ("retest" if retest else "breakout") + " entry candle"
    else:
        if formation is None:
            return None
        raw_stop = formation.bottom(i) - max(tick, cfg.stop_buffer_atr * atr)
        stop_source = "below projected lower range boundary"
    stop = round_tick(raw_stop, tick)
    if not 0 < stop < c.close:
        return None
    tolerance = engine.tolerance(i)
    levels = make_levels(bars, i, atr, tolerance, cfg)
    highs, lows = confirmed_pivots(bars, i, cfg)
    overhead = [level.at(i) for level in levels if level.side == "resistance"
                and level.at(i) > c.close + tick and engine.active(level, i, tolerance)]
    prior_highs = [price for _, price in highs if price > c.close + tick]
    targets = (overhead if cfg.target_mode == "resistance" else
               prior_highs if cfg.target_mode == "swing-high" else
               overhead + prior_highs if cfg.target_mode == "nearest" else [])
    if targets:
        target = round_tick(min(targets), tick)
        target_source = cfg.target_mode + " above entry"
    else:
        target = round_tick(c.close + cfg.reward_risk * (c.close - stop), tick, upwards=True)
        target_source = f"{cfg.reward_risk:g}R" + (
            " (no eligible overhead level; fallback)" if cfg.target_mode != "rr" else "")
    if target <= c.close:
        return None
    references: dict = {"swing high": highs[-1][1] if highs else None,
                        "swing low": lows[-1][1] if lows else None}
    for kind in ("support", "resistance", "support trend line", "resistance trend line"):
        relevant = [level for level in levels if level.kind == kind
                    and engine.active(level, i, tolerance)]
        references[kind] = min(relevant, key=lambda level: abs(level.at(i) - c.close)).at(i) if relevant else None
    next_resistances = sorted(price for price in overhead + prior_highs if price > target + tick)
    extension_target = (round_tick(next_resistances[0], tick) if next_resistances else
                        round_tick(c.close + 2 * (c.close - stop), tick, upwards=True))
    if extension_target <= target:
        extension_target = None
    tracking = observe_managed_signal(
        bars, i, stop, target, tick=tick, enabled=cfg.breakeven_at_half_target,
        target_shift_enabled=cfg.target_shift_after_first_target,
        extension_target=extension_target) if include_outcome else {}
    outcome, outcome_date = tracking.get("observed_outcome", ""), tracking.get("outcome_date", "")
    effective_stop = tracking.get("effective_stop_loss", stop)
    initial_stop_source = stop_source
    if tracking.get("breakeven_activated"):
        stop_source = "entry price after reaching 50% of target distance"
    if tracking.get("original_target_stop_activated"):
        stop_source = "original target price after target extension"
    effective_target = tracking.get("effective_target_price", target)
    return {"Stock name": instrument["symbol"], "Entry price": f"{c.close:.2f}",
            "Stop loss": f"{effective_stop:.2f}", "Target price": f"{effective_target:.2f}",
            "initial_target_price": target, "extension_target_price": extension_target,
            "company_name": instrument["company_name"], "signal_date": c.date.isoformat(),
            "scenario": setup.scenario, "reference_kind": setup.reference.kind,
            "reference_price": round(setup.reference.at(i), 4),
            "reference_tests": len(setup.reference.tests),
            "previous_break_date": bars[setup.broken_at].date.isoformat() if setup.broken_at is not None else "",
            "range_start": bars[formation.start].date.isoformat() if formation else "",
            "range_end": bars[formation.end - 1].date.isoformat() if formation else "",
            "range_bars": formation.length if formation else 0,
            "range_slope_per_bar": round(formation.slope, 6) if formation else "",
            "range_height_at_entry": round(formation.upper - formation.lower, 4) if formation else "",
            "entry_body_to_range": round(c.body / (formation.upper - formation.lower), 4) if formation else "",
            "volume_ratio": round(c.volume / engine.volumes[i], 4),
            "prior_atr": round(atr, 4), "stop_source": stop_source,
            "target_source": target_source, "risk_reward": round((target - c.close) / (c.close - stop), 4),
            "observed_outcome": outcome, "outcome_date": outcome_date,
            "six_reference_levels": json.dumps(references, sort_keys=True),
            "instrument_token": instrument["instrument_token"], "initial_stop_source": initial_stop_source, **tracking}


def scan_stock(bars: list[Candle], instrument: dict, cfg: StrategyConfig,
               window_start: dt.date) -> tuple[Optional[dict], str]:
    minimum = max(cfg.atr_period + cfg.min_range_bars,
                  cfg.comparison_period, 2 * cfg.swing_bars + cfg.min_touch_gap + 1)
    if len(bars) <= minimum:
        return None, "insufficient daily candles for indicator warm-up"
    engine = Strategy(bars, instrument["tick_size"], cfg)
    for i in range(len(bars) - 1, minimum - 1, -1):
        if bars[i].date < window_start:
            break
        for setup in engine.setups(i):
            signal = make_signal(engine, instrument, i, setup)
            if signal is not None:
                return signal, "qualified"
    return None, "no qualifying signal in the requested market-session window"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Nifty Total Market · Daily Breakout Scanner · Kite Connect only",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python breakout_algo.py                         Log in and scan the 750-stock universe
  python breakout_algo.py --prepare-only          Download universe and map tokens
  python breakout_algo.py --signal-days 5          Rank signals from last 5 sessions
  python breakout_algo.py --stop-mode candle      Use 2 x full entry-candle stop
  python breakout_algo.py --target-mode nearest   Nearest prior high/resistance
  python breakout_algo.py --set volume_multiple=1.8 --set short_body_atr=0.5
  python breakout_algo.py --write-settings strategy_settings.json
  python breakout_algo.py --settings strategy_settings.json
  python breakout_algo.py --self-test             Run offline verification

The main CSV always has exactly four columns. Signal dates and setup details
are in signals_audit.csv. Numerical assumptions are explained at the top of
this file; --show-settings displays their current values.
""")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare-only", action="store_true", help="download universe and NSE token mapping, then stop")
    action.add_argument("--login-url", action="store_true", help="show your login URL without making network requests")
    action.add_argument("--login-only", action="store_true", help="log in and save today's Kite session")
    action.add_argument("--self-test", action="store_true", help="offline strategy/API-handling verification; no credentials needed")
    action.add_argument("--show-settings", action="store_true", help="print numerical strategy defaults/current settings")
    action.add_argument("--write-settings", type=Path, metavar="FILE", help="save editable strategy settings to JSON")
    parser.add_argument("--credentials", type=Path, default=BASE / "credentials.rtf", help="RTF, text/.env, or JSON credentials file")
    parser.add_argument("--session-file", type=Path, default=BASE / "kite_session.json", help="private local session file")
    parser.add_argument("--request-token", help="fresh request_token or complete redirected URL (interactive paste is also supported)")
    parser.add_argument("--no-browser", action="store_true", help="print login link without opening a browser")
    parser.add_argument("--non-interactive", action="store_true", help="exit with login instructions instead of prompting")
    parser.add_argument("--cache-dir", type=Path, default=BASE / "data_cache", help="universe, instruments, and daily data directory")
    parser.add_argument("--results-dir", type=Path, default=BASE / "results", help="parent folder for dated scan results")
    parser.add_argument("--universe-file", type=Path, help="use an official Nifty Total Market constituent CSV downloaded manually")
    parser.add_argument("--refresh", action="store_true", help="redownload today's universe, instruments, and candles")
    parser.add_argument("--allow-partial", action="store_true", help="explicitly permit unmapped stocks or failed historical downloads")
    parser.add_argument("--history-days", type=int, default=730, help="calendar days of history to download (default: 730)")
    parser.add_argument("--signal-days", type=int, default=20, help="market sessions in the signal-ranking window (default: 20)")
    parser.add_argument("--as-of", type=dt.date.fromisoformat, metavar="YYYY-MM-DD", help="scan only candles through this date")
    parser.add_argument("--market-close", default="15:45", metavar="HH:MM", help="IST time after which today's candle is complete (default: 15:45)")
    parser.add_argument("--top", type=int, default=30, help="maximum console rows; all signals are always saved (default: 30)")
    parser.add_argument("--settings", type=Path, help="load a JSON object of StrategyConfig settings")
    parser.add_argument("--set", action="append", default=[], metavar="NAME=VALUE", help="override any strategy setting; repeat as needed")
    parser.add_argument("--stop-mode", choices=["range", "candle"], help="breakout stop selection (default: range)")
    parser.add_argument("--retest-stop", choices=["entry-candle", "range"], help="direct retest stop policy (default: entry-candle)")
    parser.add_argument("--target-mode", choices=["rr", "resistance", "swing-high", "nearest"], help="target selection (default: rr = 1.5R)")
    parser.add_argument("--max-range-bars", type=int, help="optional range search cap; 0 = no fixed maximum")
    return parser


def load_settings(args) -> StrategyConfig:
    cfg = StrategyConfig()
    overrides: dict = {}
    if args.settings:
        try:
            overrides = json.loads(args.settings.read_text())
        except (ValueError, OSError) as exc:
            raise AlgoError("Could not read strategy settings JSON: " + safe_message(exc)) from None
        if not isinstance(overrides, dict):
            raise AlgoError("Settings must be a JSON object.")
    for assignment in args.set:
        if "=" not in assignment:
            raise AlgoError("Use --set NAME=VALUE, for example --set volume_multiple=1.8")
        key, value = assignment.split("=", 1)
        overrides[key.strip()] = value.strip()
    for key in ("stop_mode", "retest_stop", "target_mode", "max_range_bars"):
        if getattr(args, key) is not None:
            overrides[key] = getattr(args, key)
    for key, value in overrides.items():
        if key not in {field.name for field in dataclasses.fields(cfg)}:
            raise AlgoError(f"Unknown strategy setting: {key}. Use --show-settings for valid names.")
        expected_type = type(getattr(cfg, key))
        try:
            if expected_type is bool:
                if type(value) is bool:
                    converted = value
                elif isinstance(value, str) and value.lower() in {"true", "false"}:
                    converted = value.lower() == "true"
                else:
                    raise ValueError
            else:
                converted = expected_type(value)
        except (ValueError, TypeError):
            raise AlgoError(f"Invalid value for strategy setting {key}.") from None
        if expected_type is int and (isinstance(value, bool) or str(converted) != str(value)):
            raise AlgoError(f"Strategy setting {key} requires a whole number.")
        setattr(cfg, key, converted)
    cfg.validate()
    return cfg


def rank_signals(signals: list[dict]) -> list[dict]:
    # Stable date-descending sort; symbol is the deterministic tie-breaker.
    return sorted(sorted(signals, key=lambda s: s["Stock name"]),
                  key=lambda s: s["signal_date"], reverse=True)


def print_signals(signals: list[dict], top: int) -> None:
    if not signals:
        print("\nNo qualifying signals found with the current strategy settings.")
        return
    widths = [max(len(column), max(len(row[column]) for row in signals[:top]))
              for column in OUTPUT_COLUMNS]
    previous_date = ""
    for row in signals[:top]:
        if row["signal_date"] != previous_date:
            previous_date = row["signal_date"]
            print(f"\nSignals confirmed on {previous_date} (daily close):")
            print(" | ".join(column.ljust(width) for column, width in zip(OUTPUT_COLUMNS, widths)))
            print("-+-".join("-" * width for width in widths))
        print(" | ".join(row[column].ljust(width) for column, width in zip(OUTPUT_COLUMNS, widths)))
    if len(signals) > top:
        print(f"\nShowing {top} of {len(signals)} signals; the CSV contains every signal.")


def run_scan(kite: KiteConnect, instruments: list[dict], universe: dict,
             missing: list[dict], cfg: StrategyConfig, args) -> int:
    try:
        close_time = dt.datetime.strptime(args.market_close, "%H:%M").time()
    except ValueError:
        raise AlgoError("--market-close must be an IST time such as 15:45.") from None
    end = completed_date(args.as_of, close_time)
    start = end - dt.timedelta(days=args.history_days - 1)
    run_dir = getattr(args, "run_dir", None) or args.results_dir / now_ist().strftime("%Y%m%d_%H%M%S_%f")
    run_dir.mkdir(parents=True, exist_ok=False)
    report = {"version": VERSION, "started_at": now_ist().isoformat(),
              "management_rule_version": BREAKEVEN_RULE_VERSION,
              "status": "fetching", "universe": universe,
              "data_source": "Kite Connect daily historical API", "from": start.isoformat(),
              "through": end.isoformat(), "settings": dataclasses.asdict(cfg),
              "requested_signal_sessions": args.signal_days,
              "coverage": [], "errors": [], "exclusions": [],
              "notes": ["Latest signal per stock, newest signal date first; ties alphabetical.",
                        "Current constituents used, including for past --as-of dates.",
                        "Historical signal closes are reference prices, not executed trades.",
                        "Undefined requirements have explicit configurable defaults; see file docstring.",
                        "At half the entry-to-target distance the stop moves to entry, before fees and gap/slippage effects.",
                        "Target extension never raises the stop above entry. A separate exit applies on a return to the original target; gaps fill at the open.",
                        "Daily OHLC order uncertainty is flagged and uses the conservative managed-stop path."]}
    write_json(run_dir / "run.json", report)
    write_csv(run_dir / "universe_mapping.csv",
              ["symbol", "company_name", "series", "kite_symbol", "isin", "instrument_token", "tick_size"], instruments)
    histories: dict[str, list[Candle]] = {}
    print(f"\nFetching daily candles: {start} through {end}.")
    print("Only completed daily candles are scanned. Downloads resume from today's cache.")
    try:
        for count, instrument in enumerate(instruments, 1):
            symbol = instrument["symbol"]
            print(f"[{count:3}/{len(instruments)}] {symbol:<18}", end=" ", flush=True)
            try:
                bars, cached = fetch_history(kite, instrument, start, end, args)
                histories[symbol] = bars
                report["coverage"].append({"symbol": symbol, "bars": len(bars),
                                           "last_date": bars[-1].date.isoformat(), "cache_used": cached})
                print(f"{len(bars):4} candles · through {bars[-1].date}" + (" · cached" if cached else ""))
            except LoginRequired:
                print("session expired")
                raise
            except KiteError as exc:
                if exc.status in {401, 403}:
                    print("access denied")
                    raise  # Never repeat an entitlement failure across the universe.
                print("failed: " + safe_message(exc))
                report["errors"].append({"symbol": symbol, "reason": safe_message(exc)})
            except AlgoError as exc:
                print("failed: " + safe_message(exc))
                report["errors"].append({"symbol": symbol, "reason": safe_message(exc)})
            write_json(run_dir / "run.json", report)
        if not histories:
            raise AlgoError("No historical data was downloaded; no signals can be generated.")
        if report["errors"] and not args.allow_partial:
            raise AlgoError(f"{len(report['errors'])} history downloads failed. Completed downloads are cached. "
                            "Run again to retry, or use --allow-partial to explicitly accept incomplete results.")
        sessions = sorted({c.date for bars in histories.values() for c in bars if c.volume > 0})
        if not sessions:
            raise AlgoError("No traded daily sessions in downloaded Kite data.")
        window = sessions[-args.signal_days:]
        report.update({"signal_window_start": window[0].isoformat(),
                       "latest_market_session": window[-1].isoformat(),
                       "actual_signal_sessions": len(window), "status": "scanning"})
        print(f"\nScanning the last {len(window)} market sessions: {window[0]} to {window[-1]}...")
        signals = []
        for instrument in instruments:
            symbol = instrument["symbol"]
            if symbol not in histories:
                continue
            bars = histories[symbol]
            signal, reason = scan_stock(bars, instrument, cfg, window[0])
            if signal:
                signal["last_available_candle"] = bars[-1].date.isoformat()
                signals.append(signal)
            else:
                report["exclusions"].append({"symbol": symbol, "reason": reason})
        signals = rank_signals(signals)
        write_csv(run_dir / "signals.csv", OUTPUT_COLUMNS, signals)
        audit_columns = ["signal_date"] + OUTPUT_COLUMNS + [
            "company_name", "scenario", "reference_kind", "reference_price", "reference_tests",
            "previous_break_date", "range_start", "range_end", "range_bars", "range_slope_per_bar",
            "range_height_at_entry", "entry_body_to_range", "volume_ratio", "prior_atr",
            "stop_source", "target_source", "risk_reward", "observed_outcome", "outcome_date",
            "last_available_candle", "six_reference_levels", "instrument_token", "initial_stop_loss", "initial_stop_source",
            "initial_target_price", "extension_target_price", "effective_target_price",
            "effective_stop_loss", "breakeven_enabled", "breakeven_trigger_price", "breakeven_activated",
            "breakeven_activated_date", "breakeven_activation_at_open", "target_shift_enabled", "target_shift_trigger_price",
            "target_shift_activated", "target_shift_activated_date", "original_target_stop_activated", "original_target_exit_activated",
            "management_ambiguous", "management_rule_version"]
        write_csv(run_dir / "signals_audit.csv", audit_columns, signals)
        report.update({"status": "complete" if not (missing or report["errors"]) else "partial",
                       "completed_at": now_ist().isoformat(), "signal_count": len(signals),
                       "downloaded_stocks": len(histories), "unmapped_count": len(missing)})
        print_signals(signals, args.top)
        print(f"\nSignals: {len(signals)} · Coverage: {len(histories)}/{len(instruments)} · Status: {report['status']}")
        print("Four-column results: " + str(run_dir / "signals.csv"))
        print("Signal dates and setup details: " + str(run_dir / "signals_audit.csv"))
        print("Settings, coverage, and exclusions: " + str(run_dir / "run.json"))
        return 0
    except (AlgoError, KeyboardInterrupt, OSError) as exc:
        report.update({"status": "interrupted" if isinstance(exc, KeyboardInterrupt) else "failed",
                       "failure": "Interrupted by user" if isinstance(exc, KeyboardInterrupt) else safe_message(exc)})
        print("\nRun details saved: " + str(run_dir / "run.json"))
        raise
    finally:
        write_json(run_dir / "run.json", report)


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.self_test:
            return self_test()
        cfg = load_settings(args)
        if args.show_settings or args.write_settings:
            if args.write_settings:
                write_json(args.write_settings, dataclasses.asdict(cfg))
                print("Editable settings saved: " + str(args.write_settings.resolve()))
            else:
                print(json.dumps(dataclasses.asdict(cfg), indent=2))
                print("\nAll undefined rules are implementation assumptions; see the file docstring.")
            return 0
        if args.history_days < 60 or args.signal_days < 1 or args.top < 1:
            raise AlgoError("Use --history-days >=60, --signal-days >=1, and --top >=1.")
        credentials = read_credentials(args.credentials)
        kite = KiteConnect(credentials["api_key"])
        if args.login_url:
            print(kite.login_url())
            return 0
        print("\nNIFTY TOTAL MARKET · 750 · DAILY BREAKOUT SCANNER")
        print("Kite Connect market data · NSE cash equities · Newest signals first")
        if args.login_only:
            authenticate(kite, credentials, args)
            return 0
        instruments, universe, missing = prepare_universe(kite, args)
        if args.prepare_only:
            print("Preparation complete. Symbol/token mapping: " + str(args.cache_dir / "universe_mapping.csv"))
            return 0
        authenticate(kite, credentials, args)
        return run_scan(kite, instruments, universe, missing, cfg, args)
    except LoginRequired as exc:
        print("\nLogin needed: " + safe_message(exc), file=sys.stderr)
        return 3
    except (AlgoError, OSError, UnicodeError) as exc:
        print("\nUnable to finish: " + safe_message(exc), file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Completed downloads are cached for the next run.", file=sys.stderr)
        return 130


def self_test() -> int:
    """Meaningful offline fixtures; synthetic prices never enter real outputs."""
    import contextlib
    import unittest
    from unittest import mock

    cfg = StrategyConfig(swing_bars=1, min_touch_gap=2, atr_period=3,
                         comparison_period=3, max_slope_atr=0)
    instrument = {"symbol": "TEST", "company_name": "Offline fixture", "isin": "",
                  "instrument_token": 1, "tick_size": 0.05}

    def candle(index, o=97.0, h=99.0, l=96.0, c=97.2, v=100):
        return Candle(dt.date(2025, 1, 1) + dt.timedelta(days=index), o, h, l, c, v)

    def resistance_fixture():
        bars = [candle(i) for i in range(24)]
        rows = [(97.8, 100, 96.5, 98), (97.2, 98.5, 96, 97),
                (97.8, 100, 96, 98), (97.8, 98.5, 96.5, 98),
                (98.5, 99.5, 97, 98.6), (98.6, 99.4, 97.4, 98.7),
                (98.7, 99.5, 97.5, 98.8), (98.8, 103, 98.5, 102.8)]
        bars.extend(candle(24 + i, *row, v=300 if i == 7 else 100)
                    for i, row in enumerate(rows))
        return bars

    def continuation_fixture(retest=False):
        bars = resistance_fixture()
        for close in (102.2, 102.4, 102.5):
            bars.append(candle(len(bars), close - .2, 105, 101, close))
        bars.append(candle(len(bars), 100.4, 104.6, 100, 104.4, 400) if retest else
                    candle(len(bars), 102.5, 107, 102, 106.8, 400))
        return bars

    def support_fixture():
        bars = [candle(i, 93, 94, 92, 93.2) for i in range(24)]
        for low in (90, 92, 90, 92, 92, 92):
            bars.append(candle(len(bars), 93, 94, low, 93.2))
        bars.append(candle(len(bars), 93.2, 97, 93, 96.8, 300))
        return bars

    class Verification(unittest.TestCase):
        def test_rtf_textedit_escaped_newlines_and_metadata(self):
            rtf = ("{\\rtf1\\ansi{\\fonttbl{\\f0 ignored;}}"
                   "{\\*\\generator ignored;}api_key=examplekey\\\napi_secret=examplesecret\\par}")
            self.assertEqual(rtf_to_text(rtf).strip(), "api_key=examplekey\napi_secret=examplesecret")

        def test_credentials_rtf_and_json(self):
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "credentials.rtf"
                path.write_text("{\\rtf1 api_key=examplekey\\\napi_secret=examplesecret}")
                self.assertEqual(read_credentials(path)["api_secret"], "examplesecret")
                path.write_text('{"api_key":"examplekey","api_secret":"examplesecret"}')
                self.assertEqual(read_credentials(path)["api_key"], "examplekey")

        def test_missing_duplicate_credentials_rejected(self):
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "credentials.txt"
                for text in ("api_key=abc", "api_key=abc\napi_key=def\napi_secret=secret"):
                    path.write_text(text)
                    with self.assertRaises(AlgoError):
                        read_credentials(path)

        def test_universe_validates_count_and_rejects_html(self):
            text = "Company Name,Symbol,Series\n" + "\n".join(
                f"Company {i},S{i:03},EQ" for i in range(750))
            self.assertEqual(len(parse_universe(text)), 750)
            for invalid in ("<html>blocked</html>", text.replace("S001", "S000"),
                            "Company Name,Symbol\nOne,ONE\n"):
                with self.assertRaises(AlgoError):
                    parse_universe(invalid)

        def test_only_exact_nse_cash_equities_mapped(self):
            text = "tradingsymbol,instrument_token,exchange,segment,instrument_type,tick_size\n"
            text += "ABC,1,NSE,NSE,EQ,0.05\nABC,2,BSE,BSE,EQ,0.05\n"
            text += "ABCFUT,3,NFO,NFO-FUT,FUT,0.05\n"
            result = parse_instruments(text)
            self.assertEqual(list(result), ["ABC"])
            self.assertEqual(result["ABC"]["instrument_token"], 1)

        def test_official_cash_series_suffix_mapping(self):
            with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
                path = Path(folder)
                universe = "Company Name,Symbol,Series\n" + "\n".join(
                    f"Company {i},S{i:03},EQ" for i in range(749))
                universe += "\nEmbassy,EMBASSY,RR\n"
                universe_path = path / "official.csv"
                universe_path.write_text(universe)
                master = "tradingsymbol,instrument_token,exchange,segment,instrument_type,tick_size\n"
                master += "\n".join(f"S{i:03},{i+1},NSE,NSE,EQ,0.05" for i in range(749))
                master += "\nEMBASSY-RR,500,NSE,NSE,EQ,0.01\n"
                fake = mock.Mock()
                fake.request.return_value = master
                args = build_parser().parse_args(["--cache-dir", str(path / "cache"),
                                                   "--universe-file", str(universe_path)])
                mapped, metadata, missing = prepare_universe(fake, args)
                self.assertEqual(len(mapped), 750)
                self.assertEqual(missing, [])
                embassy = next(row for row in mapped if row["symbol"] == "EMBASSY")
                self.assertEqual(embassy["kite_symbol"], "EMBASSY-RR")
                self.assertEqual(embassy["instrument_token"], 500)

        def test_completed_daily_cutoff_and_asof(self):
            morning = dt.datetime(2025, 2, 3, 10, 0, tzinfo=IST)
            evening = morning.replace(hour=16)
            self.assertEqual(completed_date(None, dt.time(15, 45), morning), dt.date(2025, 2, 2))
            self.assertEqual(completed_date(None, dt.time(15, 45), evening), dt.date(2025, 2, 3))
            self.assertEqual(completed_date(dt.date(2025, 1, 31), dt.time(15, 45), evening), dt.date(2025, 1, 31))
            with self.assertRaises(AlgoError):
                completed_date(dt.date(2030, 1, 1), dt.time(15, 45), evening)

        def test_bad_ohlc_and_conflicting_duplicates_rejected(self):
            invalid = [["2025-01-01", 10, 9, 8, 10, 100],
                       ["2025-01-01", 10, 11, 9, float("nan"), 100]]
            date = dt.date(2025, 1, 1)
            for row in invalid:
                with self.assertRaises(AlgoError):
                    candles_from_rows([row], date, date)
            with self.assertRaises(AlgoError):
                candles_from_rows([[str(date), 10, 11, 9, 10, 100],
                                   [str(date), 10, 11, 9, 10.5, 100]], date, date)

        def test_rolling_comparisons_exclude_entry_bar(self):
            self.assertEqual(rolling_prior([1., 2., 3., 1000.], 3), [None, None, None, 2.])

        def test_pivot_needs_right_hand_confirmation(self):
            bars = [candle(i, 97, 99 + i, 96, 98) for i in range(4)]
            highs, _ = confirmed_pivots(bars, len(bars), cfg)
            self.assertEqual(highs, [])

        def test_resistance_breakout_requires_two_tests(self):
            bars = resistance_fixture()
            setups = Strategy(bars, .05, cfg).setups(len(bars) - 1)
            candidates = [s for s in setups if s.scenario.startswith("6.1")]
            self.assertTrue(candidates)
            self.assertGreaterEqual(len(candidates[0].reference.tests), 2)
            self.assertAlmostEqual(candidates[0].reference.at(len(bars) - 1), 100,
                                   delta=Strategy(bars, .05, cfg).tolerance(len(bars) - 1))

        def test_minor_range_break_does_not_replace_horizontal_resistance(self):
            bars = resistance_fixture()
            bars[-1] = candle(len(bars) - 1, 98.8, 100, 98.7, 99.9, 300)
            setups = Strategy(bars, .05, cfg).setups(len(bars) - 1)
            self.assertFalse([s for s in setups if s.scenario.startswith("6.1")])

        def test_clustered_resistance_uses_outer_boundary(self):
            bars = resistance_fixture()
            engine = Strategy(bars, .05, cfg)
            levels = make_levels(bars, len(bars) - 1, engine.atrs[-1], engine.tolerance(len(bars) - 1), cfg)
            clustered = [level for level in levels if level.side == "resistance" and not level.slope
                         and 24 in level.tests and 26 in level.tests]
            self.assertTrue(clustered)
            self.assertTrue(all(level.at(len(bars) - 1) == 100 for level in clustered))

        def test_support_range_breakout(self):
            bars = support_fixture()
            setups = Strategy(bars, .05, cfg).setups(len(bars) - 1)
            self.assertTrue([s for s in setups if s.scenario.startswith("6.3")])

        def test_above_resistance_range_breakout(self):
            bars = continuation_fixture()
            setups = Strategy(bars, .05, cfg).setups(len(bars) - 1)
            self.assertTrue([s for s in setups if s.scenario == "6.2 above-resistance range breakout"])

        def test_direct_bullish_retest_does_not_need_new_range_break(self):
            bars = continuation_fixture(retest=True)
            engine = Strategy(bars, .05, cfg)
            setups = engine.setups(len(bars) - 1)
            retests = [s for s in setups if s.scenario == "6.2 bullish retest"]
            self.assertTrue(retests)
            self.assertLess(bars[-1].close, 105)
            signal = make_signal(engine, instrument, len(bars) - 1, retests[0])
            self.assertAlmostEqual(float(signal["Stop loss"]), 95.2)
            self.assertIn("retest", signal["stop_source"])

        def test_retest_rejected_after_closing_below_former_resistance(self):
            bars = continuation_fixture(retest=True)
            bars[33] = candle(33, 102, 103, 98, 99)
            setups = Strategy(bars, .05, cfg).setups(len(bars) - 1)
            self.assertFalse([s for s in setups if s.scenario == "6.2 bullish retest"
                              and abs(s.reference.at(len(bars) - 1) - 100) < .1])

        def test_range_can_exceed_ten_candles_and_entry_is_separate(self):
            bars = resistance_fixture()
            formations = Strategy(bars, .05, cfg).formations(len(bars) - 1)
            self.assertTrue(any(f.length > 10 for f in formations))
            self.assertTrue(all(f.end == len(bars) - 1 for f in formations))

        def test_at_least_three_short_body_candles_required(self):
            bars = resistance_fixture()
            bars[-4] = candle(len(bars) - 4, 94, 100, 93, 99, 100)
            self.assertEqual(Strategy(bars, .05, cfg).formations(len(bars) - 1), [])

        def test_sloping_ranges_and_vertical_height(self):
            bars = [candle(i, 96 + .2 * i, 98 + .2 * i, 95 + .2 * i,
                           96.1 + .2 * i) for i in range(30)]
            config = dataclasses.replace(cfg, max_slope_atr=.35)
            formations = Strategy(bars, .05, config).formations(len(bars) - 1)
            sloping = [f for f in formations if f.slope > .1]
            self.assertTrue(sloping)
            f = sloping[0]
            self.assertAlmostEqual(f.top(f.start) - f.bottom(f.start),
                                   f.top(f.end) - f.bottom(f.end))

        def test_volume_and_momentum_required(self):
            bars = resistance_fixture()
            bars[-1] = dataclasses.replace(bars[-1], volume=50)
            self.assertEqual(Strategy(bars, .05, cfg).setups(len(bars) - 1), [])

        def test_wicks_in_candle_stop_and_rr_uses_risk_distance(self):
            bars = resistance_fixture()
            config = dataclasses.replace(cfg, stop_mode="candle")
            engine = Strategy(bars, .05, config)
            setup = engine.setups(len(bars) - 1)[0]
            signal = make_signal(engine, instrument, len(bars) - 1, setup)
            expected_stop = round_tick(bars[-1].close - 2 * bars[-1].size, .05)
            self.assertEqual(float(signal["Stop loss"]), expected_stop)
            expected_target = round_tick(bars[-1].close + 1.5 * (bars[-1].close - expected_stop), .05, True)
            self.assertEqual(float(signal["Target price"]), expected_target)

        def test_range_stop_below_lower_boundary(self):
            bars = resistance_fixture()
            engine = Strategy(bars, .05, cfg)
            setup = engine.setups(len(bars) - 1)[0]
            signal = make_signal(engine, instrument, len(bars) - 1, setup)
            self.assertLess(float(signal["Stop loss"]), setup.formation.bottom(len(bars) - 1))

        def test_no_future_candle_leakage_into_setup_or_entry_levels(self):
            bars = resistance_fixture()
            i = len(bars) - 1
            original = Strategy(bars, .05, cfg)
            extended = Strategy(bars + [candle(i + 1, 200, 500, 50, 400, 99999)], .05, cfg)
            self.assertEqual(original.setups(i), extended.setups(i))
            first = make_signal(original, instrument, i, original.setups(i)[0])
            second = make_signal(extended, instrument, i, extended.setups(i)[0])
            for field in OUTPUT_COLUMNS + ["six_reference_levels", "scenario"]:
                self.assertEqual(first[field], second[field])

        def test_newest_signal_ranking_and_tie_break(self):
            signals = [{"Stock name": "Z", "signal_date": "2025-01-03"},
                       {"Stock name": "A", "signal_date": "2025-01-01"},
                       {"Stock name": "B", "signal_date": "2025-01-03"}]
            self.assertEqual([s["Stock name"] for s in rank_signals(signals)], ["B", "Z", "A"])

        def test_latest_signal_per_stock_and_window_cutoff(self):
            bars = resistance_fixture()
            signal, _ = scan_stock(bars, instrument, cfg, bars[-1].date)
            self.assertEqual(signal["signal_date"], bars[-1].date.isoformat())
            signal, _ = scan_stock(bars, instrument, cfg, bars[-1].date + dt.timedelta(days=1))
            self.assertIsNone(signal)

        def test_ambiguous_same_day_stop_and_target(self):
            bars = [candle(0), candle(1, 100, 110, 90, 100)]
            outcome, date = observed_outcome(bars, 0, 95, 105)
            self.assertIn("ambiguous", outcome)
            self.assertEqual(date, bars[1].date.isoformat())

        def test_settings_reject_unknowns_nonfinite_and_invalid_ranges(self):
            for assignment in ("oops=1", "touch_atr=nan", "min_range_bars=2",
                               "swing_bars=1.2", "target_mode=wrong"):
                args = build_parser().parse_args(["--set", assignment])
                with self.assertRaises(AlgoError):
                    load_settings(args)

        def test_request_token_extraction(self):
            url = "http://127.0.0.1/?action=login&status=success&request_token=exampletoken"
            self.assertEqual(request_token_from(url), "exampletoken")
            with self.assertRaises(AlgoError):
                request_token_from("http://127.0.0.1/?status=error&request_token=badtoken")

        def test_session_checksum_and_private_persistence(self):
            class FakeKite(KiteConnect):
                def request(self, path, params=None, **kwargs):
                    if path == "/session/token":
                        expected = hashlib.sha256(b"examplekeyexampletokenexamplesecret").hexdigest()
                        if params["checksum"] != expected:
                            raise AssertionError("Session checksum mismatch")
                        return {"access_token": "exampleaccess"}
                    return {}
            with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
                path = Path(folder) / "kite_session.json"
                args = build_parser().parse_args(["--session-file", str(path),
                                                  "--request-token", "exampletoken"])
                authenticate(FakeKite("examplekey"), {"api_secret": "examplesecret"}, args)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                stored = path.read_text()
                self.assertNotIn("examplesecret", stored)
                self.assertNotIn("exampletoken", stored)
                self.assertIn("exampleaccess", stored)

        def test_rate_limit_retry_and_expired_token(self):
            error = HTTPError("https://api.kite.trade/test", 429, "limited", {},
                              io.BytesIO(b'{"error_type":"GeneralException"}'))
            with mock.patch(__name__ + ".http_bytes", side_effect=[error, b'{"status":"success","data":{}}']), \
                    mock.patch(__name__ + ".time.sleep"):
                self.assertEqual(KiteConnect("key").request("/test"), {})
            error = HTTPError("https://api.kite.trade/test", 403, "expired", {},
                              io.BytesIO(b'{"error_type":"TokenException"}'))
            with mock.patch(__name__ + ".http_bytes", side_effect=error):
                with self.assertRaises(LoginRequired):
                    KiteConnect("key").request("/test")

        def test_end_to_end_fetch_cache_scan_and_exact_four_column_export(self):
            bars = resistance_fixture()

            class FakeKite:
                calls = 0

                def request(self, path, params):
                    self.calls += 1
                    self_path = "/instruments/historical/1/day"
                    if path != self_path or params["continuous"] != 0:
                        raise AssertionError("Unexpected market-data endpoint")
                    start, end = dt.date.fromisoformat(params["from"][:10]), dt.date.fromisoformat(params["to"][:10])
                    if (end - start).days > 364:
                        raise AssertionError("Historical chunk too large")
                    return {"candles": [[str(c.date), c.open, c.high, c.low, c.close, c.volume]
                                        for c in bars if start <= c.date <= end]}

            with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
                args = build_parser().parse_args(["--cache-dir", folder + "/cache", "--results-dir", folder + "/results",
                                                  "--as-of", str(bars[-1].date)])
                fake = FakeKite()
                self.assertEqual(run_scan(fake, [instrument], {}, [], cfg, args), 0)
                self.assertEqual(fake.calls, 2)
                signal_file = next((Path(folder) / "results").glob("*/signals.csv"))
                with signal_file.open() as stream:
                    reader = csv.DictReader(stream)
                    self.assertEqual(reader.fieldnames, OUTPUT_COLUMNS)
                    self.assertEqual(next(reader)["Stock name"], "TEST")
                audit = signal_file.with_name("signals_audit.csv")
                with audit.open() as stream:
                    self.assertEqual(next(csv.DictReader(stream))["signal_date"], str(bars[-1].date))
                start = bars[-1].date - dt.timedelta(days=729)
                loaded, cached = fetch_history(fake, instrument, start, bars[-1].date, args)
                self.assertTrue(cached)
                self.assertEqual(fake.calls, 2)
                self.assertEqual(loaded, bars)

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Verification)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())

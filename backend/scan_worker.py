"""Detached scan worker: survives browser refreshes and FastAPI code reloads."""

import csv
import datetime as dt
import io
import os
from pathlib import Path
import re
import signal
import sys
import time

from kiteconnect import KiteConnect, exceptions as errors
import breakout_algo as algo
from backend.main import SessionStore, DEFAULT_SESSION_PATH
from backend.terminal import read_json, number


class SDKMarketClient:
    def __init__(self, sdk):
        self.sdk = sdk
        self.last_request = 0.0

    def request(self, path, params=None, raw=False):
        for attempt in range(4):
            time.sleep(max(0.0, .4 - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            try:
                if path == "/instruments/NSE" and raw:
                    rows = self.sdk.instruments("NSE")
                    stream = io.StringIO()
                    columns = ["tradingsymbol", "instrument_token", "exchange", "segment", "instrument_type", "tick_size"]
                    writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
                    writer.writeheader()
                    writer.writerows(rows)
                    return stream.getvalue()
                match = re.fullmatch(r"/instruments/historical/(\d+)/day", path)
                if not match:
                    raise algo.AlgoError("Unsupported scanner market-data request.")
                rows = self.sdk.historical_data(int(match[1]), params["from"], params["to"],
                                                "day", continuous=False, oi=False)
                return {"candles": [[row["date"].isoformat(), row["open"], row["high"], row["low"],
                                     row["close"], row["volume"]] for row in rows]}
            except errors.TokenException:
                raise algo.LoginRequired("Kite session ended. Reconnect, then refresh the scan.") from None
            except errors.PermissionException:
                raise algo.KiteError("Kite historical-data access is not enabled for this app.", 403) from None
            except (errors.NetworkException, errors.GeneralException) as exc:
                if attempt < 3 and (getattr(exc, "code", 500) >= 429):
                    time.sleep(2 ** attempt)
                    continue
                raise algo.AlgoError("Kite could not return market data. Please retry the refresh.") from None
            except errors.KiteException:
                raise algo.AlgoError("Kite rejected a market-data request. Check your app permissions and retry.") from None


def main(folder_name):
    if not re.fullmatch(r"[0-9]{8}_[0-9]{6}_[a-f0-9]{32}", folder_name):
        return 1
    root = Path(__file__).resolve().parent.parent
    folder = root / "data_cache/terminal/jobs" / folder_name
    job = read_json(folder / "job.json")
    if not job:
        return 1

    def interrupted(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupted)
    job.update(state="running", message="Downloading the official universe and fresh Kite daily candles.")
    algo.write_json(folder / "job.json", job)
    try:
        session = SessionStore(Path(os.environ.get("KITE_SESSION_PATH", str(DEFAULT_SESSION_PATH)))).load()
        if session is None or session.expires_at <= algo.now_ist():
            raise algo.LoginRequired("Your Kite session expired. Reconnect and refresh again.")
        algo.SENSITIVE_VALUES.update({session.api_key, session.access_token})
        sdk = KiteConnect(api_key=session.api_key, timeout=20)
        sdk.set_access_token(session.access_token)
        client = SDKMarketClient(sdk)
        args = algo.build_parser().parse_args(["--non-interactive", "--no-browser", "--refresh", "--allow-partial",
                                               "--signal-days", str(job["signal_days"])])
        args.run_dir = root / "results" / job["run_name"]
        instruments, metadata, missing = algo.prepare_universe(client, args)
        algo.run_scan(client, instruments, metadata, missing,
                      algo.StrategyConfig(**job.get("strategy", {})), args)
        # Quotes are separate from completed-candle signals, and timestamped.
        try:
            values = {}
            for offset in range(0, len(instruments), 500):
                values.update(sdk.quote(["NSE:" + item["kite_symbol"] for item in instruments[offset:offset + 500]]))
            stocks = {}
            for item in instruments:
                quote = values.get("NSE:" + item["kite_symbol"], {})
                price, previous = number(quote.get("last_price")), number(quote.get("ohlc", {}).get("close"))
                if price is None:
                    continue
                timestamp = quote.get("last_trade_time") or quote.get("timestamp")
                stocks[item["symbol"]] = {"last_price": price, "previous_close": previous,
                    "change_pct": (price / previous - 1) * 100 if previous else None,
                    "volume": number(quote.get("volume")), "as_of": timestamp.isoformat() if hasattr(timestamp, "isoformat") else None,
                    "source": "kite_quote"}
            algo.write_json(root / "data_cache/terminal/quotes.json", {"fetched_at": algo.now_ist().isoformat(), "stocks": stocks})
            job["message"] = "Fresh data downloaded. Ranked signals and price snapshot updated."
        except Exception:
            algo.write_json(root / "data_cache/terminal/quotes.json", {"fetched_at": None, "stocks": {}})
            job["message"] = "The scan is complete. Live quotes were unavailable; completed daily closes are shown."
        job["state"] = "complete"
    except algo.LoginRequired:
        job.update(state="failed", message="Kite session expired. Reconnect, then refresh again. Previous results have been kept.")
    except KeyboardInterrupt:
        job.update(state="failed", message="The scan was interrupted. Refresh to retry. Previous results have been kept.")
    except Exception:
        job.update(state="failed", message="The refresh could not finish. Check Kite access and connectivity, then retry. Previous results have been kept.")
    finally:
        job["finished_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
        algo.write_json(folder / "job.json", job)
    return 0 if job["state"] == "complete" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

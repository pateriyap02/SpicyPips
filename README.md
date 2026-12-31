# Spicy Pips

Indian-market breakout scanner and trading terminal (FastAPI backend, React frontend).

## Quick Start

Requires Python 3.12+ and Node 22+.

```bash
git clone https://github.com/pateriyap02/SpicyPips
cd SpicyPips
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
npm --prefix frontend ci && npm --prefix frontend run build
.venv/bin/python dev.py
```

Then open the local address it prints.

## Angel One credentials

Click **Angel One** in the terminal and enter your own SmartAPI **API key,
client code / user ID, PIN and TOTP secret**. They are saved only on your
computer (`.angelone_credentials.json`, gitignored) and sent only to Angel
One when you click Connect; the TOTP code is generated from your secret.
Alternatively set `ANGELONE_API_KEY`, `ANGELONE_CLIENT_CODE`, `ANGELONE_PIN`
and `ANGELONE_TOTP_SECRET` environment variables (see `.env.example`).
Never commit credentials. No orders are placed.

## Target extension at eighty percent

New scans and analyses extend to the next eligible target when price achieves
80% of the original entry-to-target distance. The halfway break-even trigger
stays at 50%. The stop remains at its original level or at entry after break-even;
target extension never raises it above entry. The separate original-target
return exit activates only after price actually reaches the original target.
For example: entry 100, original target 110; extend at 108, arm the original-target
return exit only at 110, and close on a subsequent return to 110. With no eligible
higher target, the original target remains the exit. Saved reports retain their
rule version; refresh to obtain newly calculated signals and statistics.

## Stop loss capped at entry

New scans and analyses keep the initial stop below entry. Only an activated
halfway break-even rule can move the stop, and it moves exactly to entry.
Target extension does not change this stop. The earlier return-to-original-target
rule remains a separate target exit and displays TP, including when price gaps
through that target-return level. Saved reports retain their historical exits;
the interface displays their initial/break-even risk stop separately from the
original-target return level. New shared lists refresh under the updated rules.

## Saved signal list retention

After a complete latest shortlist is safely published, superseded saved signal
lists for the same settings are removed. Failed or partial fetches retain earlier
copies. Other management combinations keep their current lists, and historical
trade reports and source histories remain available.

## Demo portfolio

The Your Workspace menu includes a private Demo portfolio for every verified account.
There is no demo-cash balance or funding limit. Buy from a stock row, stock details, or the portfolio.
The purchase window accepts quantity, target, stop loss, and market or limit entry.
Market buys use the server's saved quote. Limit buys fill on a
later saved quote at or below the limit; a price outside the planned stop/target
cancels the entry. Cancel pending orders, or close an
open position at the saved quote. Demo orders never call broker order APIs.

Holdings and orders persist in `.myalgo_demo/portfolio.sqlite3`, separate
from historical reports. Back up this private database with the account databases.
Orders are updated atomically and purchase retries do not duplicate orders.
Price observations are checked every 15 seconds while Demo portfolio is open;
this is snapshot-based simulation, with zero demo fees and slippage. It uses the
shared halfway break-even and original-target-protection rules, and shows returns
as percentages of entry value. Performance screen is no longer a workspace page.
Stock logos use circular clips with full image coverage and no border or padding.

## Target-extension protective exit

New scans and analyses use management rules `original-target-protection-v3`.
When an eligible target extension activates at the first target, the original
target becomes the protective stop. If price returns to it before reaching the
extended target, the trade closes there. A gap through that level exits at the
opening price, with the configured adverse slippage and fees. This protection is
part of target extension and applies even when the halfway break-even switch is
off. The initial risk and planned reward/risk remain fixed for accounting.

The scanner, historical reports, performance screens and weekly/custom selection
all use the same exit logic. Daily candles with uncertain exit order follow the
selected same-bar policy and retain ambiguity flags. New results recalculate P&L,
holding times, win rates, profit factors and rankings using the changed exits.
Saved reports keep their original management version and are marked for refresh;
opening their trade logs preserves their original rules. Refresh the shortlist or
run a new analysis/screen to obtain results under the new rules.

## Weekly high-probability selection

Prior win rate for new high-probability scans is now a **non-loss rate**:
(profitable + net break-even prior closed trades) / all prior closed trades × 100.
Net break-even uses the existing accounting tolerance after configured costs;
a break-even stop exit that loses money after costs is still a loss. Profit
factor, monetary P&L, holding time and the general historical report win rate
retain their existing definitions. Selection policy v2 and per-row outcome counts
record the changed basis. Old snapshots remain immutable and require refresh.

The Trade selection dropdown defaults to **Weekly top five · automatic**. This
view keeps its selection filters fixed and exposes only two trade-management
switches: move the stop to break-even halfway to target, and extend the target
after the first target. Both are enabled by default. The
shared list always uses server defaults. A Fetch button beside the selector
loads the latest shared list or starts the default scan if it is stale; it
accepts only those two Boolean switches, never manual selection filters.
Two sort buttons below the weekly selector reorder the displayed five by
shortest average holding sessions or highest prior win rate. Sorting leaves
qualification and saved reports unchanged; missing holding values sort last.
Each sort toggles independently. Both on uses shortest hold first and highest
win rate to break ties; both off restores the original weekly ranking.
Each combination has a separate shared cache and immutable trade-log snapshot;
changing switches never changes another user’s list or an older report. A new
combination can be prepared with Fetch. Same-day saved prices are reused. Choosing **Custom analysis · manual
filters** reveals the separate private scan form and saved custom reports;
returning to Weekly top five hides those controls and restores the automatic
list without changing it. Both modes retain historical trade-log access. Break-even is still a single
move to entry, with no further trailing steps. Target extension is a single move
to an eligible higher level. The stop can arm on the same move that extends the
target, before a later reversal.

New High Probability Trades scans select **at most five signals per Monday–Sunday
week across the entire Nifty Total Market universe**, ranked by prior win rate.
The automatic defaults require win rate above 30%, profit factor above 1, at
least five prior closed trades and reward/risk of at least 2R. These replace the
legacy profit-factor cutoff of 50 that left the automatic list empty. The
Original preset retains that older cutoff separately. All saved filters still apply;
fewer matches are reported without filling the list with unqualified trades.
Ties use more prior closed trades, then higher profit factor, earlier signal date,
and symbol. Partial weeks rank only the dates inside the requested signal window.

The new default is **five years** of daily history before each signal. If coverage
is insufficient, use the longest covered window among three, two and one year,
then the available warmed-up history. Each row records the actual window and
whether it fell back. Win rate and average holding sessions/calendar days use
only trades signalled inside that window and closed strictly before the signal.
The shared list publishes the current week's selected signals, checked through
the latest completed trading day. Rankings can change during an unfinished week.

This is a versioned stock-selection change, separate from the original entry,
exit and trade-management strategy. The Original and Balanced preset files and
older reports remain unchanged. The new weekly preset is separate; cached lists
without the new selection version must refresh. Trade logs retain saved settings,
candles, qualification history and average-hold statistics. No trading orders are
placed by a scan.

## Expanded selection universe

All new scans, performance screens, high-probability prescans and stock pickers
use the official **Nifty Total Market** index, NSE's 750-stock universe. The current
published file contains **753 securities**; **751** map to Kite NSE cash instruments
and **2** are reported as unmapped. Published additions are retained.

Existing results retain their original universe and settings. The terminal marks
older scans for refresh; historical reports are not relabelled as expanded scans.
The earlier Balanced calibration used Nifty 500 and has not been revalidated on
the expanded universe. Kite quote requests remain batched at 500 instruments.

Source: [NSE Indices Nifty Total Market](https://www.niftyindices.com/indices/equity/broad-based-indices/nifty-total-market).

## Website access and administration

MyAlgo now has separate user and administrator entry points. Open
[administration](http://127.0.0.1:5173/admin) and enter your configured owner
**API Key** and **API Secret** to sign in directly. No trader login or separate
email account is required for this path. A valid saved Kite session is reused;
otherwise complete Zerodha sign-in, then manage Kite and open the full market
terminal. An optional email/password owner account is also supported. Broker
controls, performance screens and settings require owner sign-in. Signed-in
users can read the shared cached market feed and start its shared scanner. Each
user's historical analyses and saved reports remain private to that account.

User terminals stay locked until the administrator signs in using the configured
**API Key** and **API Secret** and Kite verifies the matching market connection.
A saved broker file or administrator email/password login alone does not unlock
users. Administrator sign-out, administrator-session expiry, or a failed/expired
Kite connection closes user market access, including access from saved user cookies.
The market feed and scanner pause with the Kite gate; user sign-in, profiles,
watchlists, and private reports remain available during that pause.

Once the administrator connection is ready, the public `/` entry point uses one
Google button for both sign-in and first-time account creation when Supabase is
configured. Existing built-in accounts and their private data are not merged
automatically. On Google sign-in, MyAlgo can move a local workspace only when
the verified Google email matches that local account. It leaves the SQLite source
intact; users without a matching local account continue with their own Google
workspace, and unrelated local data remains separate. Customer accounts cannot
manage Kite, edit settings, or open administrator performance screens. See
[account storage and hosting](deploy/README.md).

For versioned database migrations and data backup/restore, see
[staging data operations](deploy/STAGING.md).

The older local Kite workflow below applies **after** administrator sign-in.

# MyAlgo · Stock terminal

The market terminal opens automatically after Kite login. It connects the
existing daily breakout engine to the full Nifty 500 universe.

## Terminal features

- **Selected stocks:** newest qualifying signal per stock, with signal date,
  entry, stop loss, target, latest price snapshot, setup, and observed outcome.
- **All stocks:** every constituent, including stocks without a qualifying signal.
- **Refresh data & run algo:** downloads a fresh official constituent list,
  maps NSE instruments, refetches daily history through the Kite Python SDK,
  reruns the strategy, and updates a quote snapshot for all universe stocks.
- **Trade-management switches:** before each scan, independently turn on the
  break-even stop at 50% of target distance and/or target extension. After the
  first target is reached, extension uses the next resistance known at signal
  time, falling back to 2R from entry when no higher resistance is available.
  The selected settings are saved with the scan and its audit log.
- **Persistent progress:** scans run in a separate worker and continue through
  browser refreshes or backend code reloads. Duplicate refreshes attach to the
  current scan. Previous results stay available until a complete new result exists.
- **Explore:** search symbols or company names, filter setups and outcomes,
  sort, paginate, and maintain a browser-local watchlist of stock symbols.
- **Stock details:** click a stock to view its daily candlestick chart,
  entry/stop/target levels, setup evidence, volume strength, and risk/reward.
- **Strategy criteria:** inspect the numerical assumptions used by the scanner.
- **Export:** download the required four-column selected-stock CSV.

The scan-window control selects how many completed trading sessions to search;
choose the two trade-management switches, then press **Refresh data & run algo**
to apply them. A complete refresh of the full
universe can take several minutes because Kite historical requests are paced.
Signals use completed daily candles (today is excluded before 15:45 IST).
Quotes are snapshots taken after a scan, not a continuous streaming feed.
On weekends and holidays, the latest completed trading session remains the
signal date. Refresh never places an order.

Scanner job state is in `data_cache/terminal/jobs/`; each completed scan is saved
under `results/`. Authentication secrets are never included in these HTTP views.

A local React + Vite frontend and Python FastAPI backend. The default login form
requires only the API key and API secret. It sends these to FastAPI and opens
Zerodha's sign-in. The backend automatically captures the request token from
Kite's registered browser redirect, calls the official Python SDK's
`generate_session()`, saves the access token, and returns to the terminal.
The access token never goes to React, browser storage, or a URL.

## Single-stock historical analysis

The configured market universe is the official **Nifty 500** constituent list.
The published file may contain additional securities (501 at the time of this
update); all published members are kept. Quote snapshots are fetched in batches
of at most 500, following the Kite quote API limit. Older completed scans retain
their actual universe label and remain available until a new scan completes.
The terminal tells you when saved results need a universe refresh.
The UI scanner keeps successfully downloaded stocks when a published security
cannot be mapped or fetched and explicitly marks the completed scan as partial,
showing source constituent count, unmapped securities, and download errors.

The backend can analyze **one manually selected stock from the mapped Nifty 500 universe or shortlist**
over **1, 2, 3, or 5 calendar years** (default: 2). It downloads only that instrument's
Kite daily history, plus earlier candles needed to initialize the strategy.
It does not download history for the other universe stocks or rerun the full universe.
The historical cache is separate from the market terminal cache.

Open **Historical analysis** from the terminal navigation, or choose **Analyze
this stock’s history** inside a shortlisted stock's detail panel. Use **Search stocks manually** to find a symbol or company, select a matching result,
select **1 year**, **2 years**, **3 years**, or **5 years**, and press **Run historical
analysis**. Two visible switches independently control break-even at halfway to
the first target and target extension to the next resistance known at signal
time, falling back to 2R from entry. The execution/strategy settings section lets
you adjust share quantity, fees, slippage, overlap rules, same-day exit assumptions, target
reward/risk, and volume/body thresholds. Saved analyses and in-progress jobs are
restored when you return or refresh the page.

Results show realized profitability and risk metrics, a cumulative realized-P&L
curve, a filterable trade ledger with expandable details, setup/month/year
breakdowns, exact strategy settings, and a CSV download. Changing the form does
not alter a saved report; run a new analysis to apply the changed settings.
The terminal's existing scan window still controls its recent-signal scanner,
separately from this historical period.

Each trade's **Details** section also includes its saved daily candlestick chart,
volume, signal/entry/exit markers, and stop/target levels. Switch between **Full
trade**, **Entry setup**, and **Exit context**, then hover or use the candle slider
to inspect OHLCV. Chart data comes from the same analysis snapshot, with surrounding
candles for context; opening a chart does not download Kite data again. Pending
and skipped signals do not receive invented entry/exit fills.

The same feature is also available directly through the backend API:

1. `GET /api/backtests/options` returns the currently shortlisted symbols, allowed
   periods, execution defaults, and all strategy defaults.
2. `POST /api/backtests` starts a persistent background analysis. For example:

   ```json
   {
     "symbol": "AUROPHARMA",
     "years": 2,
     "quantity": 1,
     "fee_bps": 10,
     "slippage_bps": 5,
     "position_mode": "independent_signals",
     "same_bar_policy": "stop_first",
     "strategy": {"reward_risk": 1.5}
   }
   ```

   Use a symbol returned by the options endpoint. Fees and slippage in this
   example are illustrative estimates. Both default to zero; reports explicitly
   warn when no costs are configured. Strategy overrides use the same validated
   parameter names as the existing scanner.
3. The response contains `job.id`; poll `GET /api/backtests/{id}` until its state
   is `complete` or `failed`. Browser refreshes and backend reloads do not stop a
   worker. Identical active requests attach to the same job; a different request
   receives HTTP 409 while an analysis is running.
4. `GET /api/backtests/{id}/result` returns the report and every historical signal.
   `GET /api/backtests/{id}/trades.csv` downloads the complete trade ledger.
   `GET /api/backtests` lists the 20 most recent analyses.

Dates are anchored to the latest date eligible for completed daily candles
(15:45 IST cutoff); the report also states the actual last candle returned by
Kite. A February 29 anniversary becomes February 28 in a non-leap year.
The report distinguishes insufficient listing history/warm-up from a full period
with no signals. Each report records its exact strategy and execution settings.

The signal engine evaluates every eligible historical day using prior indicators
and already-confirmed reference levels. It retains the existing strategy's
preferred setup for each day instead of keeping only the newest signal. Trades
enter at the **next traded session's open**, with adverse slippage rounded to the
instrument tick size. An opening price outside the initial stop or target skips
the entry. When enabled, break-even moves the stop to entry at halfway to the
first target; target extension moves the target to the next resistance known at
signal time or to 2R from entry. Stops crossed by an opening gap fill at that
open. Target gaps receive the applicable target price without a favorable gap
bonus. Adverse exit slippage is applied to both stop and target fills. Both
switches are recorded with each backtest and performance screen.

If both stop and target touch within a candle, the default is `stop_first`;
`target_first` is an alternative sensitivity assumption. Such trades are always
flagged because daily OHLC cannot establish their intraday ordering. The last
signal may be pending if no next session exists, and positions still open at the
period end are marked separately rather than forced into realized results.

`independent_signals` retains every possible signal as a separate hypothetical
trade and flags overlaps. `one_position` suppresses another entry while a prior
position is still open, while retaining the skipped signal and its reason. No
same-open re-entry is assumed on a prior position's exit day. These are trade
statistics with fixed share quantity, not a capital-constrained portfolio or
compounded investment return. No orders are placed.

The report includes overall and setup metrics, closed-trade monthly/yearly
breakdowns by exit date, and a daily realized-P&L curve:

| Metric | Definition |
| --- | --- |
| `net_pnl` | Realized price P&L minus configured entry and exit fees |
| `profit_factor` | Sum of positive net trade P&L / absolute sum of negative net trade P&L |
| `win_loss_count_ratio` | Number of winning closed trades / number of losing closed trades |
| `payoff_ratio` | Average net winning trade / absolute average net losing trade |
| `win_rate_pct` | Net winning trades / all closed trades, including breakevens |
| `average_signal_reward_risk` | Mean target-to-stop reward/risk using the original signal close |
| `average_planned_reward_risk` | Mean reward/risk using actual hypothetical entry fills |
| `expectancy_net_r` | Mean net P&L / initial entry-to-stop risk across closed trades |
| `maximum_realized_drawdown` | Largest peak-to-trough decline in cumulative daily realized P&L |

Open and pending trades do not enter closed-trade profitability metrics.
Undefined ratios are JSON `null`, including profit factor when there are no
losing trades. `gross_profit` and `gross_loss` are the positive and negative
components of **net** trade P&L used in profit factor. Fees are configured basis
points charged separately to both notionals, not a full brokerage/tax schedule.
Drawdown excludes unrealized fluctuations; no CAGR or portfolio Sharpe is implied.
The current shortlist and currently mapped instrument are used, with Kite prices
as supplied: there is no historical membership reconstruction, dividend accounting,
or additional corporate-action adjustment. See the
[official Kite historical-data API](https://kite.trade/docs/connect/v3/historical/).

Saved jobs and reports are under `data_cache/backtests/jobs/`. Authentication
credentials are never included in job arguments, reports, exports, or API views.

## High probability trades

The **Original strategy** remains separate from the experimental **Balanced
candidate**. Select the profile in the high-probability filters; adjustments are
marked Custom and each saved scan records its profile and exact settings.
The historical comparison did not find a validated profitable replacement that
met the four-trades-per-week goal, so Original remains the default. See
[the strategy research and measured results](research/STRATEGY_CHANGES.md).


In **Historical analysis**, use **High probability trades** to scan the full
current Nifty 500 universe for recent signals. Defaults are **7 calendar days**,
**win rate strictly above 30%**, **profit factor strictly above 50** (a ratio),
and **minimum reward/risk of 2R**. All filters are adjustable, including the
historical performance period (default 2 years), minimum closed trades, fees,
and slippage. The selected reward/risk also sets the strategy’s fallback target;
signals with a lower actual entry reward/risk are excluded.

The **Latest trading-day shortlist** is prescanned with the default filters and
shared with signed-in users. It shows signals from the latest actual trading day
in the downloaded candles, including coverage exclusions and the update date.
The server refreshes this default list in the background when the administrator's
market connection is ready; users can read it without starting a personal scan.
A completed empty list is shown separately from a scan still waiting or refreshing.

Each matching signal has **View historical trade logs**. It opens that stock's
historical report using the selected scan's saved profile, reward/risk, execution
costs, trade-management settings, date range, and candles. Changes made to the
filter form do not alter an existing scan's logs. The selected signal is highlighted;
the report shows the earlier statistics used to qualify it and includes charts,
full trade history, and CSV export. Reports opened from the shared prescanned
list are saved privately to the signed-in account. Opening a log does not download
new broker data.

Both **High probability trades** and **Build your analysis** have collapse/expand
buttons that retain entered settings.

Press **Find high probability trades** to start a custom scan. Scans are paced, saved privately
per account, and restored after refresh. Statistics use only trades closed before
each signal; undefined ratios (including no-loss samples) and incomplete histories
do not qualify. The date window ends at the completed-candle cutoff and saved
results show their exact dates and filters. Partial coverage lists excluded stocks.
The scan does not place orders.

## Nifty 500 performance shortlist

Open **Performance screen** in the terminal navigation. Choose any combination
of **1, 2, 3, and 5 years**, then select whether a stock must meet the conditions
in **every selected period** (default) or **any selected period**. A stock qualifies
only when **both** its net closed-trade win rate is **strictly greater than 75%**
and its profit factor is **strictly greater than 2** in the same period. Values
equal to either cutoff fail. The configurable minimum closed-trade count defaults
to one; counts are always visible next to the ratios.

Press **Screen Nifty 500** to start the full-universe download and evaluation.
Opening the page does not start downloads. The worker downloads the longest
selected period plus warm-up once per stock, reuses its signals for shorter
periods, saves progress, and continues through browser/backend reloads. Other
market downloads cannot start while the screen runs. A full screen can take
considerably longer than a single-stock analysis.

The results table initially shows qualified stocks. Switch to **All analyzed
stocks** to inspect exclusions, including short histories and undefined profit
factors. A period needs eligible history from within seven calendar days of its
requested start and data through within seven days of its end. IPOs with less
history cannot pass a longer horizon. A zero-loss sample has an undefined profit
factor and is excluded rather than assigned an invented value. Missing/malformed
histories and unmapped securities are reported; partial coverage is labeled.

Select a **Trade report** period and use **View trades** to open that stock's
full report, ledger, CSV, and individual trade charts. It reuses the screen's
saved history without another Kite download. The latest performance shortlist
also feeds the historical-analysis stock picker alongside daily-scan selections.

API: `GET /api/screenings/options`, `GET /api/screenings`, `POST /api/screenings`,
`GET /api/screenings/{id}`, and `GET /api/screenings/{id}/result`. Start requests
accept the normal execution/strategy settings plus `periods`, `match_mode`
(`all` or `any`), and `min_closed_trades`. Open a saved stock report with
`POST /api/screenings/{id}/stocks/{symbol}/analysis?years=5`.

Sources: [official Nifty 500 constituents](https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv)
and [Kite quote batch limits](https://kite.trade/docs/connect/v3/market-quotes/).

## Run the app

Dependencies are already installed in this workspace. From any folder, run:

```sh
python dev.py
```

Open [administration](http://127.0.0.1:5173/admin). Both servers reload when code changes.
Press **Ctrl+C** in the terminal to stop both.

The macOS `Open MyAlgo.command` launcher also loads optional local provider
settings from the ignored `deploy/local.env` file. Start from
[`deploy/local.env.example`](deploy/local.env.example),
restrict the filled file to your account (`chmod 600 deploy/local.env`), and
restart through the launcher to apply Google sign-in settings. The public key is
sent to the browser by Supabase's supported client flow; never put a service-role
key in this file or the frontend.

For a fresh checkout, use Python 3.10+ and a Node version supported by Vite
(20.19+ or 22.12+; the installed Node 26 works):

```sh
python -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
cd frontend
npm ci
cd ..
python dev.py
```

On Windows use `.venv\Scripts\python` instead of `.venv/bin/python`.

## Login

One-time setup: in [your Kite developer app](https://developers.kite.trade/apps),
set **Redirect URL** to exactly:

```text
http://127.0.0.1:8000/api/auth/callback
```

1. Enter **API Key** and **API Secret**, then select **Login**.
2. Finish Zerodha's normal sign-in and mobile verification in the browser.
3. Kite returns to the callback; the backend captures and exchanges its token.
   You return to the stock terminal automatically. No token copying is needed.

The API key and secret alone cannot issue a request token: Kite still requires
its normal browser sign-in when a fresh session is needed. MyAlgo automatically
reuses a valid saved session without going through sign-in again.

**Enter a request token manually instead** retains the original manual fallback.
**Manage Kite connection** opens the administrative terminal without clearing the current session.
The existing connection is replaced only after a successful new login.

## Persistence during development

The backend saves `kite_session.json` at the project root using atomic writes
and owner-only permissions (`0600`). Its absolute default path is independent
of the working directory and Python process. Vite refreshes, browser reloads,
and Uvicorn reloads therefore reuse the saved access token.

This file is shared with the existing `breakout_algo.py` scanner. The backend
also accepts the scanner's earlier session format and reads its API key from
`credentials.rtf` on the server. File credentials are never used to prefill the
browser form. New logins store their API key with the token, so they do not
depend on the credentials file. The long-term session file contains no API secret
or request token.

During automatic sign-in only, the backend temporarily retains the app secret
in an owner-only file under `.kite_login_flows/`. This allows the sign-in to
survive a development reload. The flow expires after ten minutes, is consumed
once, and its file is deleted before token exchange. A background cleanup runs
every 30 seconds while the backend is running and also cleans expired attempts
after a restart. This directory is excluded from Git and is outside the frontend.
The sign-in is bound to a random state plus an HttpOnly, SameSite=Lax cookie.
Neither app secrets nor access tokens are put into redirect URLs.

Kite still expires/revokes sessions; persistence does not extend their lifetime.
The backend verifies restored sessions with `profile()`, caches successful
verification for 30 seconds, and asks for a new login after expiry or a
`TokenException`. A temporary network failure keeps the saved login intact.

The shared session contains the broker token and is ignored by Git. The Vite
root is `frontend/`, so this backend file is outside the served directory.

## Files and endpoints

| File | Purpose |
| --- | --- |
| `frontend/src/App.jsx` | Login form, status restoration, and connection state |
| `frontend/src/styles.css` | Responsive interface |
| `frontend/vite.config.js` | Proxies `/api` to FastAPI during development |
| `backend/main.py` | Official Kite SDK login, status verification, private persistence |
| `dev.py` | Starts/stops both development servers |

| Endpoint | Returns |
| --- | --- |
| `GET /api/health` | Local service health |
| `GET /api/auth/status` | Owner-only connection status; restores a saved backend session |
| `POST /api/auth/login` | Owner-only connection status after exchanging the three form fields |
| `POST /api/auth/start` | Starts automatic sign-in using only API key and secret |
| `GET /api/auth/authorize` | Sets the browser-binding cookie and opens Kite sign-in |
| `GET /api/auth/callback` | Captures the request token, exchanges it, and redirects to the terminal |
| `GET /api/terminal` | Full universe, ranked signals, scan summary, and progress |
| `POST /api/terminal/refresh?signal_days=20` | Starts or attaches to a fresh scan |
| `GET /api/terminal/job` | Persistent scan progress |
| `GET /api/terminal/stocks/{symbol}` | Cached daily chart and signal details |
| `GET /api/terminal/export` | Four-column signal CSV |

The backend keeps strict response models, does not echo validation inputs or
raw broker errors, adds `Cache-Control: no-store`, and restricts hosts and
browser origins to the local app. The market engine is shared; website access is restricted by the administrator/user boundary described above.

Optional backend environment variables:

- `KITE_SESSION_PATH`: an absolute path to a different private session file.
- `FRONTEND_ORIGINS`: comma-separated exact browser origins. Defaults to
  `http://127.0.0.1:5173,http://localhost:5173`.

Run servers separately when needed, from the project root:

```sh
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend
npm --prefix frontend run dev
```

## Verify

```sh
.venv/bin/python -m pytest backend -q
npm --prefix frontend test
npm --prefix frontend run build
```

Backend tests mock Kite; they never consume a live request token. They cover SDK
exchange, persistence across app instances, the legacy scanner session, expiry,
revocation, network outages, secret-free responses, and origin restrictions.

Primary references: [Kite SDK](https://kite.trade/docs/pykiteconnect/v4/),
[Kite login flow](https://kite.trade/docs/connect/v3/user/),
[FastAPI CORS](https://fastapi.tiangolo.com/tutorial/cors/),
[Vite](https://vite.dev/guide/).

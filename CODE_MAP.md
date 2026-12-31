# Code map

## Application

- `frontend/src/SiteRoot.jsx` owns the public ticker and application entry.
- `frontend/src/App.jsx`, `AdminPortal.jsx`, `UserPortal.jsx`, and `LocalUserPortal.jsx` own sign-in and session transitions.
- `frontend/src/Terminal.jsx` owns navigation, shared market data, and purchase-window coordination. `AsyncSection.jsx` handles optional-page loading and rendering failures.
- `frontend/src/UserWorkspace.jsx` owns private watchlists and saved reports.
- `frontend/src/DemoPortfolio.jsx` owns portfolio views and the simulated purchase form. `PortfolioReturnChart.jsx` displays private daily snapshots of combined open and closed return.
- `frontend/src/StockActions.jsx`, `StockName.jsx`, and `HeaderStockSearch.jsx` share stock actions and search behavior.
- `frontend/src/DismissibleNotice.jsx` and `InfoDisclosure.jsx` share dismissible notices and expandable explanations.
- Component CSS owns base styles. `responsive.css`, imported last, owns shared action styling and layout adjustments for smaller screens.

## Trading and data

- `trade_management.py` is the shared exit-rule implementation. Portfolio and historical simulations call it rather than implementing separate rules.
- `backend/demo_portfolio.py` stores account-scoped simulated orders, computes Indian calendar holding days, and preserves the latest observed return for each day. Manual refresh reads Kite quotes; automatic checks use saved quotes. Neither places broker orders.
- `backend/terminal.py` owns the market universe, saved quotes, stock details, logos, and scanner jobs.
- `backend/backtests.py`, `high_probability.py`, and their workers own analysis jobs and saved results. Weekly-linked reports preserve the source signal plan and qualification figures; independent report restoration excludes these linked jobs.
- `frontend/src/tradeReturns.js`, `tradeStops.js`, and `holdingDays.js` own shared display calculations.

## Security boundaries

- `backend/main.py` checks allowed origins, sessions, and account scopes before protected routes. `backend/http_security.py` bounds request bodies and defines the hosted browser policy. See `deploy/HOSTING-READINESS.md` for release checks and the remaining upstream dependency finding.
- `backend/admin_access.py`, `local_users.py`, and `user_access.py` verify administrator, local, and Google identities respectively.
- `backend/login_flow.py` owns expiring, single-use Kite login flows and callback state verification.
- Portfolio ownership is derived from the verified identity, never a request-body account ID.
- Kite credentials stay on the server. Quote errors return safe messages; incomplete refreshes preserve stored prices.
- `deploy/mac_app.py` serves only the production build and explicit browser routes. Source files and private data are outside its static directory.
- `vercel.json` and `deploy/configure_vercel.py` prepare the static frontend and same-origin API forwarding. `render.yaml` and `deploy/render_start.py` prepare one persistent Python backend. `deploy/export_source.py` packages application source while excluding private runtime data. Setup and cutover checks are in `deploy/VERCEL-RENDER.md`.

## Checks

Run from the project root:

```sh
npm --prefix frontend test
npm --prefix frontend run build
.venv/bin/python -m pytest backend -q
```

Do not delete saved reports, account databases, cached market history, or strategy versions as code cleanup. They preserve user data and reproducibility.

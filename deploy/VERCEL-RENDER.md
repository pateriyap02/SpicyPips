# Spicy Pips: GitHub, Vercel and Render

> **Current hosting choice (18 November 2026):** the owner selected Oracle Always Free instead of the paid Render backend. Continue with [ORACLE-HOSTING.md](ORACLE-HOSTING.md). The Render Blueprint remains unapplied. The rest of this guide preserves the earlier Render setup for reference.

The prepared arrangement is a private GitHub source repository, a static Vercel frontend, and one Python API service on Render with a persistent disk. The `spicy-pips` Vercel project has been created in the connected workspace, with Node 22 selected and external rewrite caching disabled. It has no deployment yet. The private GitHub repository `pateriyap02/spicy-pips` contains all 190 application source and published asset files (initial application commit `65f089db805441b17b56344eca8945e7f6640b3f`). Render and Vercel can now read the private GitHub repository. Render Blueprint `exs-dbuki1om7kps73cmlqfg` has been created in the confirmed workspace, but planning stopped with `need_payment_info`. It has no resources yet. Add a payment method in Render workspace Billing, then re-plan this existing Blueprint rather than creating another. The prepared service is $7/month plus $1.25/month for its 5 GB disk, before taxes and usage extras (verified against https://render.com/pricing.md on 18 November 2026). Review and approve the resulting plan before provisioning. The existing Mac-hosted website and DNS have not been changed.

GitHub source: https://github.com/pateriyap02/spicy-pips (private).

## How the website connects

```text
Browser → https://YOUR-FRONTEND
             ├── pages/assets → Vercel
             └── /api/*       → Render Python API → persistent disk /var/data
```

The browser continues using one origin. Vercel forwards `/api/*`, including cookies, authorization, callback responses and downloads, to the Render service. Set `PUBLIC_APP_URL` on Render to the canonical **frontend** origin, not the Render URL. Cookies remain Secure, HttpOnly and SameSite=Lax. Never enable caching of private API responses.

## 1. Connect accounts and publish the source privately

Vercel, GitHub and Render connections are confirmed. GitHub authenticates as the requested owner, and the selected Render workspace is “Pratham's workspace”. The owner created the private repository and the source upload is complete. A fresh check on 18 November 2026 confirmed that all 190 uploaded files match the local source exactly, and no unexpected files are present. Runtime data and credentials were excluded. Account connections in Codex do not automatically give Render or Vercel permission to read the private GitHub repository. The owner completed both connections on 18 November 2026; Render successfully read the Blueprint and Vercel confirms that the existing project is linked to this exact repository. Keep the repository root as the Vercel Root Directory. A source-only archive can be created without copying any account or market data:

```sh
python3 deploy/export_source.py /tmp/spicy-pips-source.zip
```

The exporter includes application code, configuration examples and already-published frontend assets. It excludes credentials, private environment files, databases, sessions, scan history, backups, tunnel configuration and original reference media. It refuses source symlinks and an existing destination archive. Do not upload the entire working folder manually. Review the archive contents before publishing.

Keep the repository private to protect the strategy source. Private repository visibility does not make credentials safe to commit; configure secret values in Render only.

## 2. Create the Render backend

Review `render.yaml` before applying it from the private repository:

| Setting | Prepared value |
| --- | --- |
| Runtime | Native Python, supported Python 3.12 minor pinned in `.python-version` |
| Region | Singapore |
| Compute | One Starter service, 0.5 CPU / 512 MB; proposed sizing, not workload-tested |
| Storage | 5 GB persistent disk mounted at `/var/data` |
| Health check | `/api/health` |
| Build | `python -m pip install -r backend/requirements.txt` |
| Start | `python deploy/render_start.py` |

Starter is a supported legacy plan name. Review the actual service, disk, bandwidth and tax prices in your Render account before provisioning; this file does not purchase them. The existing cache is approximately 1.7 GB. Monitor growth and memory during a full-universe scan; increase capacity if measurements require it. Do not add API replicas while this app uses local job locks and subprocess workers.

Supply these values through Render's private environment settings:

| Variable | Value |
| --- | --- |
| `PUBLIC_APP_URL` | Exact canonical frontend HTTPS origin, with no path |
| `MYALGO_ADMIN_KITE_API_KEY` | Existing owner's Kite key |
| `MYALGO_ADMIN_KITE_API_SECRET` | Existing owner's Kite secret |
| `SUPABASE_URL` | Existing Supabase HTTPS project origin |
| `SUPABASE_PUBLISHABLE_KEY` | Existing Supabase publishable key |

The Blueprint sets Google/Supabase login on and owner browser setup off. Render supplies `RENDER_EXTERNAL_HOSTNAME`; the API accepts only this exact service hostname in addition to the frontend hostname. It does not trust arbitrary forwarded hosts or allow every Vercel/Render domain. Keep any `FRONTEND_ORIGINS` override restricted to explicitly approved frontend origins; never use `*`.

The startup helper sets these persistent paths unless explicitly overridden to another location inside the disk:

| Data | Render location |
| --- | --- |
| Market cache and historical jobs | `/var/data/data_cache/` |
| Saved scanner results | `/var/data/results/` |
| Kite session | `/var/data/private/kite_session.json` |
| Administrator database | `/var/data/private/admin/access.sqlite3` |
| Local users and profile database | `/var/data/private/users/users.sqlite3` |
| Demo portfolios | `/var/data/private/.myalgo_demo/portfolio.sqlite3` |
| Expiring login flows | `/var/data/private/.kite_login_flows/` |

The helper creates links from the source checkout to persistent cache/result folders before importing the API or starting workers. It refuses to replace existing checkout data or unsafe links; it never deletes data to start a release.

## 3. Configure and deploy the Vercel frontend

Link the prepared `spicy-pips` Vercel project to the same private repository. **Root Directory must be the repository root**, not `frontend`: the Strategy Guide imports public JSON from `backend/`. The root `vercel.json` selects a static build and publishes only `frontend/dist`; Python code is not deployed as Vercel Functions. Keep Node 22 selected, as in the tested local build.

After Render gives you its actual service URL, generate the public routing and exact Supabase browser policy locally:

```sh
python3 deploy/configure_vercel.py \
  --backend-url https://YOUR-REAL-SERVICE.onrender.com \
  --supabase-url https://YOUR-PROJECT.supabase.co
python3 deploy/configure_vercel.py --check
```

Commit the generated public configuration to the private repository and deploy it on Vercel. These two origins are public configuration; no key, secret or token belongs in this file or the Vercel frontend environment. The initial `.invalid` placeholder deliberately fails the build preflight until a real backend is configured. The standard local Vite build remains available independently.

Explicit browser routes are `/`, `/admin`, `/terminal` and `/about`. Missing assets and arbitrary private filenames are not rewritten to the application HTML. Private APIs stay uncached; frontend HTML gets its own restrictive browser policy without replacing the backend's stronger SVG sandbox.

Use one stable production frontend URL for sign-in. Preview deployment URLs are not automatically authorized to use production accounts, cookies or callbacks. Configure isolated preview infrastructure if needed.

## 4. Preserve existing data and switch the domain

Do not put databases, session files or cached reports in GitHub to migrate them. Before moving data, take consistent private backups using SQLite's backup API or a controlled maintenance window. Transfer the backups directly to the matching Render disk paths above, with owner-only access. Preserve database migrations, owner identities and job ownership metadata. Google identities remain in the existing Supabase project.

Keep the Mac installation and its backups until the new service has passed validation. Stop writes during the final copy to avoid creating two diverging portfolio databases. Reconnect Kite on the new site instead of assuming a copied broker token remains valid.

When ready, attach the existing custom domain to Vercel and update DNS using Vercel's returned records. Do not remove the current Cloudflare Tunnel or change DNS during preparation. Confirm that Render's `PUBLIC_APP_URL`, the generated frontend policy and both authentication providers match the chosen production frontend:

- Kite Redirect URL: `https://YOUR-FRONTEND/api/auth/callback`.
- Supabase Site URL and allowed redirect URL: `https://YOUR-FRONTEND/`.
- Google's authorized OAuth callback remains the callback specified by the existing Supabase project, not a new app endpoint.

## Validation before cutover

Resume checks on 18 November 2026: all 61 deployment, source-export, and proxy-hosting tests passed; the local frontend production build succeeded. Vercel deployment remains pending until Render supplies a real backend URL. The checked-in `.invalid` backend placeholder deliberately prevents an incomplete hosted build.

Preparation checks passed: 391 backend tests on both the existing local runtime and a fresh Python 3.12.16 environment, 206 frontend tests, and a production frontend build from the source-only archive. The target-Python check used freshly installed requirements, no credentials or private data, and macOS ARM64. It does not establish Linux deployment behavior or live cross-provider authentication. All published frontend assets were retained in the export; configured private values were absent.

```sh
.venv/bin/python -m pytest backend -q
npm --prefix frontend test
npm --prefix frontend run build
```

On the actual Vercel/Render deployment, verify direct page reloads, missing-file 404s, anonymous private-API rejection, administrator login/cookie retention, Kite authorize/callback state, Google login/sign-out, isolation between two users, portfolio persistence across a Render restart, quote refresh, CSV exports and a complete background scan. Check forwarded client-IP behavior before changing proxy trust: blindly trusting visitor-supplied forwarding headers would weaken rate limits.

Local tests do not establish that the actual cross-provider proxy preserves every cookie/header or that the proposed instance can complete the largest workload. Those checks require connected hosting accounts and the deployed services. See [hosting review](HOSTING-READINESS.md) for the two unresolved upstream Kite dependency advisories.

Official references: [Vercel external rewrites](https://vercel.com/docs/routing/rewrites), [Render Blueprints](https://render.com/docs/blueprint-spec), [persistent disks](https://render.com/docs/disks), [compute plan names](https://render.com/docs/compute-plans#legacy-plan-names). Render's persistent disk requires a paid service. Vercel Hobby is for personal, non-commercial use; select a suitable plan for the intended use and review current prices in the provider dashboards.

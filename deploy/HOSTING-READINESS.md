# Hosting review — 16 November 2026

For the subsequent GitHub/Vercel/Render preparation and its current account-access status, see [Vercel and Render setup](VERCEL-RENDER.md). That preparation includes a clean-source Python 3.12 compatibility check; the original container/Linux and production cutover limitations below still apply.

The application has been prepared and tested locally. Deploying to a new server, choosing its domain, configuring its secrets and completing its OAuth callback checks remain operator actions.

## Changes made

- Historical analysis loads on demand. A failed download or rendering error produces a recoverable message instead of an empty application.
- Authenticated JSON responses can be compressed. Hashed public assets receive long-lived immutable caching; HTML and private API responses remain uncached.
- Hosted responses restrict scripts to the website itself, limit connections to the configured Supabase origin, disable embedding and unnecessary browser permissions, and enable HSTS. SVG logos retain their stronger sandbox policy.
- All request bodies are bounded at 3 MB, including chunked uploads. Avatar uploads retain their stricter 2 MB/4-megapixel limits, and only the declared JPEG, PNG or WebP decoder is tried.
- Public logo requests must refer to a known universe ISIN before contacting the external provider. This prevents arbitrary identifiers from creating unlimited remote lookups and negative-cache files.
- Docker builds now include the public JSON files imported by the frontend. Private hosting settings, tunnel credentials, account databases and SQLite sidecars are excluded from the build context.
- Production browser-route fallbacks are explicit. Missing assets and unknown file paths receive errors instead of the application HTML. API schema/documentation routes are disabled.
- The Strategy Guide now contains numbered quantitative rules with a consistency test against the owning Python defaults. Trading rules themselves were not changed.
- Historical-analysis requests and downloads explicitly select the user workspace when administrator and customer cookies coexist; a supplied invalid bearer token cannot fall back to either cookie.
- Weekly linked logs retain the source scan's strategy and prices, display its prior qualifying statistics and original signal plan, and remain separate from independent analysis controls. Independent logs hide results that do not match the selected settings.

## Dependency review and remaining finding

The installed Pillow library was upgraded from 12.3.0 to 13.0.0, and the server requirements now require the patched major version. Image-upload checks passed with it. See the [Pillow 13 release notes](https://pillow.readthedocs.io/en/stable/releasenotes/13.0.0.html).

The follow-up Python audit still reports **Autobahn 19.11.2**, pinned exactly by the current official Kite Connect 5.2.2 package:

- **PYSEC-2020-25:** redirect-header injection; fixed upstream in Autobahn 20.12.3.
- **PYSEC-2026-4027:** compressed WebSocket payload-size bypass; fixed upstream in Autobahn 26.7.1.

This application uses Kite's HTTPS methods and does not create a `KiteTicker` or expose an Autobahn WebSocket service. The affected protocol paths are therefore not used by this application. The dependency finding nevertheless remains: do not describe this build as having a clean Python dependency audit. Resolving it requires a Kite release with an updated dependency or a separately reviewed broker-client replacement. Forcing an incompatible version or silently patching the SDK was not used as a purported fix.

The frontend dependency audit reported no advisories. Advisory results are time-specific; rerun them before deployment.

## Before deploying the server

1. Use the production build, never the Vite development server. The Docker recipe uses Python 3.12 and a single API worker; shared scanner scheduling currently assumes one API process.
2. Configure `PUBLIC_APP_URL` and `FRONTEND_ORIGINS` with the real HTTPS website origin. Keep administrator credentials and session files server-side. Use the supplied environment examples, not copied private settings from this Mac.
3. Set persistent storage paths for Kite sessions, administrator/users databases, demo portfolios, market caches and analysis results. The demo portfolio lives beside the Kite session under `.myalgo_demo/`. Make and verify private backups before moving existing data; never wipe databases to deploy an update.
4. Register the final `/api/auth/callback` URL in Kite. Set the correct Supabase project and approved Google redirect URLs for the final domain.
5. Build the server images and validate the reverse-proxy configuration on the target host. Docker and Caddy were not installed in this workspace. An official Caddy validator download did not match its published checksum, so it was not executed. Validate with a trusted installation on the target host; the frontend was instead built in an isolated directory matching the container's frontend/shared-JSON layout. That passed, but it is not a full Linux container execution test.
6. Verify HTTPS, public-route loading, Google sign-in/sign-out, administrator Kite reconnect, cross-account isolation and a read-only quote refresh on the target server. No real broker orders are sent by the app.
7. Review the remaining broker dependency finding above before deciding to publish.

## Repeatable local checks

```sh
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend audit
.venv/bin/python -m pytest backend -q
.venv/bin/python -m pip check
```

This review covers the identified application and packaging issues. It is not a guarantee that every possible vulnerability has been discovered.

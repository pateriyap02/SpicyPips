# Private MyAlgo staging

This package builds the existing React terminal and Python API into a small
Docker Compose stack. Caddy serves HTTPS and asks for a staging username and
password before forwarding the site or its APIs. The Kite OAuth callback is the
only edge exception; the backend accepts it only with its short-lived state and
HttpOnly flow cookie. The market APIs remain behind the staging gate and their
existing owner/user authentication.

The API has no published host port. The Caddy proxy is the only public service.
SQLite account databases (including saved Google profile photos), Kite session/flow
state, cached market data, and job outputs use named volumes so replacing
containers does not remove application state. Historical job ownership metadata
and reports live with the jobs in the persistent results volume. Keep one API
instance: the shared scanner, performance screens, and all account-owned historical
analyses use local worker processes and files, with one active worker at a time.

SQLite schema changes use per-database `PRAGMA user_version` migrations. The API
runs them before becoming healthy; Caddy waits for the API health check. Every
upgrade that changes an existing account schema first writes a private SQLite
backup beside that database under `migration-backups/`, then applies the version
change in one transaction. A failed migration rolls back its DDL and keeps the
backup; the API stays unhealthy and Caddy does not start forwarding traffic.
The migration list is in `backend/db_migrations.py`; future changes should append
a numbered migration and leave released migrations unchanged.

## Before starting

Choose a Linux host that supports Docker Compose, a staging hostname you control,
and a persistent Docker volume store. Configure DNS for that hostname to reach
the host and allow inbound TCP ports 80 and 443. This repository does not choose
a host, create an account, change DNS, or publish anything.

For Hostinger, use a VPS with the Docker template (or an Ubuntu VPS where Docker
Engine and the Compose plugin are installed) and manage this stack over SSH with
Docker Compose. The Compose file builds both app images from the checked-out
repository and reads private env/secret files from `deploy/`, so keep that folder
on the VPS and do not paste the Compose file into a dashboard editor. Hostinger's
Docker template includes Docker and Compose; its VPS firewall must allow inbound
HTTP/HTTPS for Caddy. See Hostinger's [Docker VPS template guide](https://www.hostinger.com/support/8306612-how-to-use-the-docker-vps-template-at-hostinger/),
[SSH guide](https://www.hostinger.com/support/5723772-how-to-connect-to-your-vps-via-ssh-at-hostinger/),
and [VPS firewall guide](https://www.hostinger.com/support/4805502-how-to-set-up-a-firewall-at-vps/).
Keep a separate logical MyAlgo archive as described below; a whole VPS restore
overwrites the server state and is not a substitute for the app's portable archive.

From the repository root, prepare two private configuration files:

```sh
cp deploy/staging.env.example deploy/staging.env
cp deploy/app.env.example deploy/app.env
chmod 600 deploy/staging.env deploy/app.env
```

Replace `MYALGO_HOST` in `deploy/staging.env` and set `PUBLIC_APP_URL` in
`deploy/app.env` to the exact matching `https://` origin. Keep the staging
username in `staging.env`.

Create a bcrypt password hash using the Caddy command. Caddy prompts for the
password and prints its hash; save only that hash in `deploy/stage_password_hash`
and restrict the file to its owner (`chmod 600`). Do not place the plain staging
password in the repository or Compose configuration.

Create `deploy/kite_owner_credentials` in the existing supported credentials
format (`api_key=…` and `api_secret=…`), copy the intended staging Kite app pair
into it through your host's private file/secret workflow, and run `chmod 600` on
it. The app reads this file through a read-only Compose secret mount. Never copy
the local Kite session file; the staging server creates its own session after
the owner completes the broker sign-in. Add the final Kite redirect URL
`https://<staging-hostname>/api/auth/callback` to that Kite app's allowed
redirects.

Each secret file is ignored by Git. Check `git status` before sharing a source
archive, and keep backups of the host's named volumes and secret files separate.

## Build and start

The frontend is built from the lockfile during the image build. The API runs
without reload as a non-root user, with a read-only container filesystem except
for temporary space and the three persistent MyAlgo data volumes.

For a fresh install, create the first owner before starting the web stack. If
you imported an archive that includes the existing administrator account, skip
the owner creation command and keep its existing login:

```sh
docker compose -p myalgo-staging -f deploy/compose.staging.yaml build
# Fresh install only; skip this after importing an administrator account.
docker compose -p myalgo-staging -f deploy/compose.staging.yaml run --rm api python -m backend.admin_access
docker compose -p myalgo-staging -f deploy/compose.staging.yaml up -d
```

The owner command prompts for an email and password and creates only the first
administrator. Use the app's staging username/password at the outer Caddy prompt,
then use the owner login at `/admin` to connect the staging Kite app. Only after
the owner has explicitly connected Kite can built-in users sign up and view the
market terminal.

## Move existing local data into the first Hostinger deployment

The migration tool works with local paths and Compose volumes. It uses SQLite's
consistent backup API for both account databases and validates every archived
file by SHA-256 before importing. Stop the local app and wait for all scans,
screenings, and backtests to finish before exporting:

```sh
./.venv/bin/python -m backend.data_migration backup --output ~/myalgo-transfer.tar.gz
./.venv/bin/python -m backend.data_migration validate ~/myalgo-transfer.tar.gz
```

The archive is created with owner-only permissions. It contains the administrator
and built-in account databases when present, private workspaces and saved reports,
completed scan results, and completed analysis-job output including ownership
metadata. Password hashes are
preserved, but all administrator/user login sessions, market-gate state, and
rate-limit records are removed, so everyone signs in again and the administrator
must reconnect Kite. The archive never contains Kite API credentials, broker
access tokens, pending broker login state, Supabase-hosted workspace data, or
rebuildable daily/universe/logo caches. Those caches can be regenerated by the
app. Keep the archive private: it still contains account emails, password hashes,
watchlists, reports, and scan results. Transfer it to the server over a private
SSH/SFTP channel and remove it after verifying the import.

| Data class | Stored data | Portable archive behavior |
| --- | --- | --- |
| Durable account data | `/var/lib/myalgo/admin/access.sqlite3`, `/var/lib/myalgo/users/users.sqlite3` | Copies owner and built-in account hashes, workspaces, and reports; clears sessions, market-gate state, and rate limits. |
| Durable results | `/app/results/`, completed `data_cache/{terminal,backtests,screenings}/jobs/` | Included, including completed job reports/trades. |
| Rebuildable cache | Daily candles, quotes, universe/instrument files, company logos | Omitted; a later scan refreshes cache data. |
| Credentials and ephemeral state | Kite credential file, `kite_session.json`, pending OAuth flow files, queued/running jobs | Never copied. Export refuses while a job is marked queued or running; the new host performs a fresh Kite login. |

An unfinished job makes export stop without creating an archive. If a job is
stale after an interrupted local run, inspect it in MyAlgo before retrying; do
not delete its output as a shortcut. Export never deletes or clears the local
source data.

On the new server, prepare the app configuration and secret files, build the
images, then copy the archive into a private incoming folder readable by the API
container's UID `10001`. Validate and import before starting the services:

```sh
docker compose -p myalgo-staging -f deploy/compose.staging.yaml build
docker compose -p myalgo-staging -f deploy/compose.staging.yaml run --rm \
  -v /srv/myalgo-import:/migration:ro api \
  python -m backend.data_migration validate /migration/myalgo-transfer.tar.gz
docker compose -p myalgo-staging -f deploy/compose.staging.yaml run --rm \
  -v /srv/myalgo-import:/migration:ro api \
  python -m backend.data_migration import /migration/myalgo-transfer.tar.gz
```

Validation reports whether the archive contains the existing administrator
account, without showing its identity. If it does, keep that account and skip the
first-owner creation command. If it does not, run
`python -m backend.admin_access` once with Compose before `up -d`. Import accepts
only fresh data paths and never replaces existing database or result files. It
validates checksums and SQLite integrity before writing; on a write/migration
failure it removes files created by that import and leaves migration snapshots
available. Run it while the public stack is stopped and no workers are active.

The local app's admin password hash and built-in user password hashes migrate,
but old browser sessions do not. No local Kite session is transferred. On the
server, the owner uses the staging Basic Auth prompt, signs in to `/admin`, and
completes a fresh Kite connection using the server-mounted credentials file.
After the broker gate is open, the public sign-in page offers Google only when
`MYALGO_USER_AUTH=supabase` and Google Auth are configured. Local email/password
login is no longer shown, and local cookies are not accepted after the provider
switch. On Google sign-in, MyAlgo moves a workspace only when Google's confirmed
email matches the local account. Unmatched local data remains on the persistent
SQLite volume, is not assigned to another identity, and is reported to that user.

## Backups, updates, and restore

Before an app update, wait for all jobs to complete, stop the stack, and create
a fresh archive from the persistent volumes. The service container runs
as UID `10001`; make the host backup folder writable only by that account:

```sh
docker compose -p myalgo-staging -f deploy/compose.staging.yaml stop caddy web api
sudo install -d -o 10001 -g 10001 -m 700 /var/backups/myalgo
docker compose -p myalgo-staging -f deploy/compose.staging.yaml run --rm \
  -v /var/backups/myalgo:/backup api \
  python -m backend.data_migration backup --output /backup/myalgo-before-update.tar.gz
docker compose -p myalgo-staging -f deploy/compose.staging.yaml run --rm \
  -v /var/backups/myalgo:/backup:ro api \
  python -m backend.data_migration validate /backup/myalgo-before-update.tar.gz
docker compose -p myalgo-staging -f deploy/compose.staging.yaml up -d --build
```

This archive is a logical backup of databases and completed results, not a copy
of rebuildable market caches. Docker named volumes keep all state when containers
are recreated. Never use `down -v` during an update. Keep a private copy of the
last known-good archive outside the server as well.

If an app release fails before or during a schema migration, Caddy stays stopped
or waits on API health; migrations are transactional and do not downgrade a
database. Redeploy the previous application release with the existing volumes.
For a data restore, validate the archive and import it into fresh named volumes
or a separate fresh deployment first. The importer deliberately refuses to
overwrite populated paths; preserve the current volumes until the restored
deployment has been checked. If a migration failed, its immediate pre-migration
SQLite copy is in that database's `migration-backups/` directory.

If user workspaces and reports are stored in Supabase instead of the built-in
SQLite account database, this archive does not export them. Use a separate
Supabase database backup/restore process and retain its Auth project settings.

Check readiness and privacy:

```sh
docker compose -p myalgo-staging -f deploy/compose.staging.yaml ps
curl -I https://<staging-hostname>/terminal
curl -i https://<staging-hostname>/api/terminal
```

The first request should return `401` until the outer staging password is
provided. After the outer gate, an anonymous market API request must still
return `401` from MyAlgo. Sign in as an owner or user account to read the shared market feed. Users can
start or join the shared scanner and create account-owned historical analyses;
those jobs and their exports stay private to the creating account. Owner-only
Kite controls, settings, and performance screens remain protected by the backend
even after the staging password is accepted.

## Secrets and choices

Runtime configuration is in `deploy/app.env`; the outer gate's host and username
are in `deploy/staging.env`. The two secret files are `deploy/kite_owner_credentials`
and `deploy/stage_password_hash`. Do not commit or send them in a chat.

The defaults intentionally keep the local account database
(`MYALGO_USER_AUTH=local`), disable browser owner setup
(`MYALGO_ALLOW_LOCAL_SETUP=0`), and disable Google sign-in. With these defaults,
the public sign-in page shows a disabled Google button and a local-account
notice; it does not display another customer login method. To enable Google,
first prepare Supabase Auth and run
`supabase/migrations/202611110001_private_workspaces.sql`, then configure the
Google OAuth client and redirect URLs as described in
[the Supabase setup guide](README.md#activate-supabase-later).
The app then needs `SUPABASE_URL`, an `sb_publishable_…`
`SUPABASE_PUBLISHABLE_KEY`, `MYALGO_USER_AUTH=supabase`, and
`MYALGO_GOOGLE_LOGIN=1`. The Google client secret belongs in Supabase's provider
settings, not in MyAlgo's environment. At first Google sign-in, MyAlgo migrates
only a matching local workspace with Google's confirmed email. The local SQLite
source remains intact; unmatched accounts get a notice and are not merged with a
different Google identity. No service-role key is needed by the app.

For routine deployment, rebuild and recreate the API and web services while
keeping the named volumes:

```sh
docker compose -p myalgo-staging -f deploy/compose.staging.yaml up -d --build
```

Do not use `docker compose down -v` unless you intend to delete the account
databases, broker session, market cache, result files, and Caddy certificate
state.

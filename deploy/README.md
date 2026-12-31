# MyAlgo: private administration and public user accounts

For the prepared private GitHub repository + Vercel frontend + Render backend
setup, see [Vercel and Render](VERCEL-RENDER.md).

For hosting directly on this Mac through Cloudflare Tunnel, see
[Mac hosting](MAC-HOSTING.md).

For a prepared, password-gated Docker Compose staging stack, see
[STAGING.md](STAGING.md). It keeps staging behind Caddy Basic Auth, uses
separate container services and persistent named volumes, and requires no
hosting account or DNS change until you choose a destination.

The existing Python market engine stays on a Python-capable server. The built
React website can be served on your own domain, with `/api/*` forwarded to that
server. This repository is prepared locally; no public deployment has been made.

## Sign in as administrator with your Kite API credentials

Open <http://127.0.0.1:5173/admin>. The administrator window now accepts **API Key**
and **API Secret** directly. On this local installation, it checks the pair against
the existing private `credentials.rtf` file. No email/password account or trader
sign-in is required. Arbitrary Kite app credentials cannot grant administrator
access: only the server-configured owner pair is accepted.

After the owner check, a valid saved connection for the same API key is reused.
Otherwise, MyAlgo opens the normal Zerodha sign-in and returns to administration
automatically. API key and secret alone do not generate a fresh broker access
token; Zerodha verification is still required when its session expires.

The API secret is masked, checked on the backend, and never prefilled or placed in
browser storage or redirect URLs. Administrator sessions store only opaque token
hashes and a hash identifying the configured pair. Changing the owner pair makes
sessions for the previous pair stop authorizing requests. Failed attempts share
the same persistent rate limit as email/password sign-in. API credential login
grants administration even if the broker is offline; market actions still need a
valid broker session.

For a hosted service, configure `MYALGO_ADMIN_KITE_API_KEY` and
`MYALGO_ADMIN_KITE_API_SECRET` in your server's secret settings, or explicitly set
`MYALGO_ADMIN_KITE_CREDENTIALS_PATH` to a private credentials file. Hosted direct
login does not automatically use a local scanner file. Never expose these values
in frontend environment variables. Email/password owner login remains available
when it was configured.

## Optional owner email/password login

Restart the local app with `python dev.py`, then open
<http://127.0.0.1:5173/admin>. The launcher enables one-time setup on the loopback
interface. When Kite login is available, choose **Use owner email and password instead**. Create your owner email and a password of at least 12 characters.
Only one owner can be registered. There is no public administrator signup.

Your owner account and opaque login sessions are stored privately in
`.myalgo_admin/access.sqlite3` (ignored by Git). Passwords are salted and hashed
with scrypt. Cookies are HttpOnly and SameSite=Lax, expire after 12 hours, and
are revoked on sign-out. Five failed attempts per client in five minutes are
throttled; attempts persist across reloads. Production cookies also use Secure.

Keep this database on a persistent private disk and back it up securely. A lost
password currently needs an operator-assisted reset; there is no email password
reset or administrator MFA yet. Do not delete the database casually: that also
removes the sole owner identity and all sessions.

For a hosted installation, create the owner on the server **before exposing it**:

```sh
.venv/bin/python -m backend.admin_access
```

Use the same `MYALGO_ADMIN_DB` environment variable for this command and the
running backend. The command prompts privately for the password, creates only
the first owner, and refuses to overwrite an existing account.

## Administrator prerequisite for every user terminal

Users cannot sign in, register, restore their terminal, or read the shared market
feed/private terminal APIs until **both** conditions hold:

1. The administrator explicitly signed in with the configured API key and secret.
2. Kite verified a valid market session for that same API key.

The server records the latest API-based administrator login in its private access
database, bound to that administrator session. This survives backend reloads but
expires with the administrator session. An old saved Kite file, email/password
administrator login, another app's broker session, or an existing customer cookie
cannot open the gate. A pending Zerodha login does not unlock customers until its
callback successfully establishes the broker session.

Any administrator sign-out closes the shared user gate. Expiry, credential rotation,
connection errors and broker expiry also block customer access. The backend rejects
new account logins/registration and authenticated customer terminal requests with
`503` and `market_closed`; it never relies solely on hiding the login form. Users
can still sign out while the gate is closed. Administrator APIs remain accessible
to the authenticated owner so the owner can reconnect.

The user page displays a waiting-for-administrator screen and checks readiness
every five seconds. A rejected terminal request also removes the displayed user
workspace. Once the administrator reconnects, valid user sessions can resume and
private watchlists, preferences and reports remain intact. The broker verification
uses the existing short successful-profile cache, so broker revocation detection
follows that verification interval. Explicit administrator sign-out closes the
server gate immediately.

`GET /api/user/availability` exposes only readiness and a user-facing explanation;
it never exposes credentials, broker profile details, or administrator session IDs.
The gate applies to built-in users and provider-authenticated market requests.

## Existing built-in user accounts

The public user entry page now offers Google only. Its **Continue with Google**
button handles both returning users and first-time account creation through
Supabase Auth. When the backend is still using built-in local accounts, the page
does not show their former email/password forms or a nonfunctional Google button.
After the provider is switched to Supabase, an authenticated Google account can
claim a local workspace only when Google's verified email matches the local
account email. MyAlgo copies its watchlist, preferences and saved reports into
that Google user's Supabase rows, merging the watchlist and preserving existing
Google preferences. The SQLite source and password hashes remain untouched. If
there is no verified email match, Google sign-in still works, the existing local
data stays preserved, and the user continues with their own Google workspace.

The shared cached market feed is the same for users. Private watchlists, sort
preferences and saved market reports belong to each user ID. Local accounts and
their private workspace data remain in `.myalgo_users/users.sqlite3`; the public
page no longer offers local password registration or login, and local cookies are
not accepted after the provider switches to Supabase. See
[Choosing the user login provider](#choosing-the-user-login-provider) before
switching an installation with existing users.

Signed-in users can start the same shared scanner and view its shared progress
and results. Only one scanner, performance screen, or historical analysis worker
can run at a time, so concurrent requests across accounts receive the active
job or a wait response. Historical analysis jobs are private to their owner;
Google sign-in adds the matching verified Google identity to a previously migrated
local user's job ownership. Keep `data_cache/backtests/jobs/` on the persistent
results volume alongside the report files.

Keep this database on persistent private storage and back it up securely. Set
`MYALGO_USERS_DB` to change its location. Supabase account data is held in private
workspace tables protected by row-level security. The app's public user login and
signup interface calls only Google's Supabase OAuth provider; administrator and
Kite access remain separate.

## Website routes and permissions

| Route | Audience and behavior |
| --- | --- |
| `/` | Users: Google sign-in/account creation when Supabase is configured; otherwise an honest unavailable or migration state |
| `/admin` | Owner only: manage the shared Kite connection |
| `/terminal` | Owner: full terminal and performance screens. Signed-in users: shared market terminal and private historical analysis. |
| `/api/users/session`, `/signup`, `/login`, `/logout` | Built-in account session actions; all paths use the `/api/users` prefix |
| `/api/users/workspace`, `/api/users/reports/*` | Authenticated user only: that user's private data |
| `GET /api/terminal`, ticker, stock details, active scan status | Owner or authenticated users: shared cached market feed and scanner status |
| `POST /api/terminal/refresh` | Owner or authenticated users: enqueue or join the single shared scanner |
| `/api/backtests/*` | Owner or authenticated users: account-scoped historical analysis and exports |
| `/api/screenings/*`, `/api/admin/*`, `/api/auth/*` | Owner only: performance screens, Kite controls and settings |

A valid administrator cookie alone does not authorize reading customer workspaces.
Customer identity never grants administrator access. No broker credentials are
returned to customers. Saved customer reports and historical analysis jobs are
private; the live market snapshot and scanner results are shared.

## Choosing the user login provider

`MYALGO_USER_AUTH=auto` (default) chooses the built-in account system if Supabase
is not connected. If Supabase is configured before any built-in accounts exist,
it chooses Supabase. If local accounts already exist, `auto` keeps the local
provider. Set `MYALGO_USER_AUTH=supabase` deliberately to switch the public page
to Google. The local SQLite source remains intact. On each Google sign-in, the
server verifies the token with Supabase and releases a matching workspace only
when the Google email is confirmed and the Google provider is present. Data is
copied through the user's own Supabase session and row-level security. Unmatched
local accounts are not assigned to a different Google identity; sign-in remains
available and the page explains that their local data is still preserved.

Google users can manage a display name, profile photo, saved reports, and sign out
from the account card in the terminal sidebar, including on phones. Their verified
email and Google sign-in provider are read-only. The backend verifies each
Supabase token and stores the profile under its verified user ID in the private
`.myalgo_users/users.sqlite3` database. Uploaded photos are decoded, resized,
stripped of metadata, and re-encoded before storage; profile reads require that
user's verified Google session. The optional Google-avatar fallback accepts only
HTTPS `googleusercontent.com` hosts, and the backend never fetches avatar URLs.
The versioned user
database migration makes an automatic private backup before adding profile
storage. Keep the users database on persistent storage and include it in private
backups; no additional Supabase table, storage bucket, service-role key, or SQL
setup is required.

Use `MYALGO_USER_AUTH=local` to keep built-in accounts explicitly, or
`MYALGO_USER_AUTH=supabase` to select the external provider explicitly. Before
switching, make a private backup of the local database. No passwords or account
identities are merged. The app's only automatic data claim is the workspace move
described above: it requires a valid Google provider token and Supabase-confirmed
email matching the local account email; an email match alone is never enough.

## Activate Supabase later

1. Create a Supabase project in your account.
2. In its SQL editor run `supabase/migrations/202611110001_private_workspaces.sql`.
   It creates account-owned workspaces and reports and enables row-level security.
   Both existing-row access and inserted/updated `user_id` values must match
   `auth.uid()`. Anonymous roles receive no table access. No service-role key is
   used by this app.
3. Optionally run `supabase/tests/private_workspaces.sql` in the SQL editor. It
   checks that a second user cannot read, change, delete or impersonate the first
   user's data, and that anonymous reads fail. All test records are rolled back.
4. Configure Auth URL settings: Site URL is your actual website URL; allow its
   exact `/` redirect URL. For local testing also allow `http://127.0.0.1:5173/`.
5. MyAlgo's public user page uses Google only. The same Google control signs in
   existing Supabase users and creates a Supabase account on first use. It does
   not call email/password or email-link sign-in methods.
6. For Google, create a Web application OAuth client in Google Auth Platform.
   Add the MyAlgo HTTPS origin (for example, `https://myalgo.example.com`) as an
   authorized JavaScript origin. In authorized redirect URIs, use the callback
   URL shown on the Supabase project's Google provider page (normally
   `https://<project-ref>.supabase.co/auth/v1/callback`). In Supabase, enable
   Google and enter that OAuth client's ID and secret. Keep the Google client
   secret in Supabase; it is not a MyAlgo environment value. In Supabase URL
   Configuration, set Site URL to the MyAlgo origin and allow the exact
   `https://myalgo.example.com/` redirect. MyAlgo calls Supabase with that root
   URL as `redirectTo`; Supabase handles Google's callback before returning the
   browser to MyAlgo. Set `MYALGO_GOOGLE_LOGIN=1` only after provider setup is
   ready.
7. Set backend `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (`sb_publishable_…`),
   `MYALGO_USER_AUTH=supabase`, and `MYALGO_GOOGLE_LOGIN=1`, then restart the
   backend. The local SQLite source is retained. Matching local workspaces and
   reports move only after their owner signs in through Google with the same
   verified email; unmatched data stays preserved and is not merged. Use the new
   publishable key; legacy JWT keys and `sb_secret_…` keys are rejected.
8. Test two real accounts: add different starred stocks, save different reports,
   sign out and swap accounts, reload, and verify the separation on each device.

Supabase manages user sessions and refreshes them using its official browser
library. Account data is stored in Supabase, with row-level security enforcing
ownership independently of frontend filtering. The browser keeps the user's own
Supabase login; administrator and Kite credentials are separate. Keep the website
free of untrusted scripts. User session cookies do not grant owner privileges.

Official references: [Supabase Auth](https://supabase.com/docs/guides/auth),
[Google login](https://supabase.com/docs/guides/auth/social-sign-in/auth-google),
[Supabase redirect URLs](https://supabase.com/docs/guides/auth/redirect-urls),
[row-level security](https://supabase.com/docs/guides/database/postgres/row-level-security).

## Host on a separate website

1. Choose a Python-capable host with persistent storage for SQLite, Kite sessions,
   market cache, and background job output. This engine uses filesystem data and
   subprocess workers; static-only hosting cannot run the backend. Use one backend
   instance for now, with its existing scan lock and on-disk job state.
2. Install Python requirements and frontend dependencies, then run
   `npm --prefix frontend run build`.
3. Set the environment values shown in `.env.example`. The app does not auto-load
   `.env` files: provide these values through your host or service manager.
   `PUBLIC_APP_URL` must be your exact HTTPS website origin. It configures allowed
   hosts/origins, secure cookies, and the hosted Kite redirects. Keep frontend and
   `/api` on the same origin; do not expose the development servers publicly.
4. Provision the owner account as above. Do not enable `MYALGO_ALLOW_LOCAL_SETUP`
   on the hosted service. Setting `PUBLIC_APP_URL` disables browser owner setup
   even if that flag was accidentally enabled.
5. Start the backend without reload, bound to loopback:
   `.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log`
6. Use an HTTPS reverse proxy, for example the included `deploy/Caddyfile`.
   Set `MYALGO_HOST` to your domain and `MYALGO_DIST` to the absolute
   `frontend/dist` directory. Serve only that build output, never the project
   root, `.myalgo_admin`, session files, caches, or credentials.
7. In the Kite developer console set Redirect URL to
   `https://YOUR-DOMAIN/api/auth/callback`, then connect Kite from `/admin`.
8. Before admitting customers, verify anonymous requests receive 401 for market
   APIs, a user account can start the shared scanner and its own historical
   analysis, another user cannot read that analysis, and only your owner account
   can change Kite or open performance screens. Run the two-user checks above
   against the actual Supabase project.

Environment variables are server runtime configuration; changing them requires
a backend restart. No domain, hosting provider or Supabase account has been
created, configured or billed by this change.

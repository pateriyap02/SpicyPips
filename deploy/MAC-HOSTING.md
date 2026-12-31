# Host Spicy Pips from this Mac

Configured on November 14, 2026:

- Public website: <https://spicypips.com> (`www` redirects to this address).
- Named tunnel: `spicypips-mac` (`45f75478-de9f-44c0-bbfe-1a0111926d90`).
- Cloudflare nameservers: `jasmine.ns.cloudflare.com` and
  `rodrigo.ns.cloudflare.com`; registration remains with Hostinger.
- Background login service: `com.spicypips.host`.
- Verified over public HTTPS: pages/assets return 200; private market API
  returns 401 without sign-in; credentials and session files return 404.
- Supabase Site URL is `https://spicypips.com`, with
  `https://spicypips.com/` in the redirect allowlist.
- The existing Kite developer app redirects to
  `https://spicypips.com/api/auth/callback`.

The setup steps below document recreation. The named tunnel and login service
already exist; use the service commands for normal operation. Login provider
callback settings now match the public address as described below. Actual
account sign-in and Kite reconnection are completed by the owner in the browser.

The production website and Python API share `http://127.0.0.1:8000`.
Cloudflare Tunnel provides public HTTPS for `https://spicypips.com` without
opening router ports. The production server serves only `frontend/dist` and
the existing authenticated API. Keep one backend worker because scanner jobs
and account data use this Mac's persistent files.

## Settings

`deploy/mac_host.py` loads the existing private `deploy/local.env`, then
`deploy/mac.env`. The latter sets the HTTPS origin, disables browser owner
creation, and explicitly points at the existing owner credentials file. Both
settings files stay private. The account databases, broker session, market
cache, and reports retain their existing locations; do not delete them.

The official Apple Silicon `cloudflared` binary is in
`.hosting/bin/cloudflared`. Tunnel credentials and logs belong in `.hosting`,
which is excluded from Git. Never serve the project folder as static files.

## Domain and named tunnel

1. Complete Hostinger registration and verify the registrant email.
2. Add `spicypips.com` to Cloudflare using its Free plan. Review imported DNS
   records and preserve any email records. Change the Hostinger nameservers
   to the exact two assigned by Cloudflare. If DNSSEC is enabled, follow
   Cloudflare's migration instructions before switching nameservers.
3. Once Cloudflare shows the domain as active, authorize the local connector:

   ```sh
   .hosting/bin/cloudflared tunnel login
   .hosting/bin/cloudflared tunnel create --credentials-file "$PWD/.hosting/cloudflared/tunnel.json" spicypips-mac
   ```

4. Create `.hosting/cloudflared/config.yml` with the returned tunnel UUID and
   the absolute path to the credentials file:

   ```yaml
   tunnel: REPLACE_WITH_TUNNEL_UUID
   credentials-file: ~/.hosting/cloudflared/tunnel.json
   ingress:
     - hostname: spicypips.com
       service: http://127.0.0.1:8000
     - service: http_status:404
   ```

5. Route the domain and validate configuration. Existing conflicting website
   records need review before replacement; do not overwrite email records.

   ```sh
   .hosting/bin/cloudflared tunnel route dns spicypips-mac spicypips.com
   .hosting/bin/cloudflared tunnel --config .hosting/cloudflared/config.yml ingress validate
   ```

## Start and stop

The Mac login service can run the website and tunnel in the background:

```sh
.venv/bin/python deploy/mac_service.py install
.venv/bin/python deploy/mac_service.py status
.venv/bin/python deploy/mac_service.py stop
```

`install` starts hosting immediately and on future logins. `stop` also disables
future automatic start until `install` is run again. Logs are in
`.hosting/logs/hosting.out.log` and `.hosting/logs/hosting.err.log`. A stopped
or crashed service is restarted automatically. The Mac must be logged in;
this is a user login service rather than a boot daemon.

Build after changing the frontend:

```sh
npm --prefix frontend run build
```

Run `deploy/mac_service.py install` with the project's Python afterward to
restart hosting and load updated Python code or settings. Stop the hosting
service before using the original development launcher, which uses the same
backend port.

For foreground hosting, first stop the login service if installed, then
double-click `Host Spicy Pips.command`, or run:

```sh
.venv/bin/python deploy/mac_host.py
```

Control-C stops the app and tunnel together. The launcher waits for the local
API to become healthy before opening the tunnel, runs without development
reload, and prevents idle system sleep while active. Display sleep is allowed.
Closing the laptop lid, shutdown, loss of internet, or stopping this process
can take the site offline. Keep the Mac plugged in and its lid open.

For checks before publishing, use `--local-only`; no tunnel starts. Visit
`http://127.0.0.1:8000` to check pages. Administrator sign-in must use the public
HTTPS address because hosted cookies require HTTPS.

## Login provider callbacks

The broker authorization bridge always uses the configured public callback host,
so its state cookie is available when Kite returns. The callback checks the
expiring flow and matching cookie without depending on an administrator cookie
from another host. A completed flow returns to its initiating, approved frontend
origin. Administrator APIs and the start of a new flow remain authenticated.


- Set the Kite developer app Redirect URL to
  `https://spicypips.com/api/auth/callback`, then reconnect from
  `https://spicypips.com/admin`.
- In Supabase Auth URL Configuration, set Site URL to
  `https://spicypips.com` and allow `https://spicypips.com/` as a redirect.
  Keep any local redirect still needed for development.
- Add `https://spicypips.com` as an authorized JavaScript origin in the Google
  OAuth client. Keep the Google redirect URI set to the callback shown by
  Supabase, rather than the website's Kite callback.

## Verify

Check the public home, `/admin`, `/about`, frontend assets, and
`/api/health`. Anonymous `/api/terminal` must return 401. Private files such as
`/credentials.rtf`, `/kite_session.json`, and `/.env` must return 404.
Verify real administrator and Google logins after changing callback settings.

References: [Cloudflare named tunnel setup](https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/create-local-tunnel/),
[Cloudflare nameserver setup](https://developers.cloudflare.com/dns/zone-setups/full-setup/setup/),
[Hostinger nameservers](https://www.hostinger.com/support/1696789-how-to-change-nameservers-at-hostinger/).

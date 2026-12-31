# Spicy Pips: Oracle Always Free backend and Vercel frontend

The owner selected Oracle hosting on 18 November 2026 instead of the paid Render
service. The private GitHub source and Vercel Git connection are already in place.
Oracle account creation and temporary CLI authentication are complete. The confirmed home region is Hyderabad (`ap-hyderabad-1`). Inventory found no existing instances or boot/block volumes. Capacity reports returned `OUT_OF_HOST_CAPACITY` for both `VM.Standard.A1.Flex` and `VM.Standard.E2.1.Micro`. One direct A1 launch (1 OCPU, 6 GB RAM, 50 GB boot disk) also failed with `Out of host capacity.` No VM or disk was provisioned. All five empty network resources created for that attempt were removed after verifying that no instance or boot volume existed. The saved deployment state is `.hosting/oracle/provision-state.json`; reconcile it before any retry. Oracle capacity is the current blocker; do not upgrade to paid resources. No Oracle resource, DNS change, data
migration, or Vercel release has happened yet. Do not approve the unused Render
Blueprint `exs-dbuki1om7kps73cmlqfg`.

## Server selection

In the new account's home region, create one **Always Free eligible** instance:

| Setting | Initial choice |
| --- | --- |
| Image | Canonical Ubuntu 24.04 LTS, ARM64 |
| Shape | `VM.Standard.A1.Flex` |
| Size | 1 OCPU and 6 GB RAM |
| Boot volume | 50 GB, within the account's free storage allocation |
| Network | Public subnet and public IPv4 address |
| SSH user | `ubuntu` |
| SSH key | Upload `/tmp/spicy-pips-oracle-public-key.pub` from the Mac |

The matching private key stays in `.hosting/oracle/deploy_key`; it is excluded
from source exports, GitHub and remote build contexts. Never paste it into chat.

The verified free allocation for a new Always Free tenancy is 1,500 A1 OCPU hours
and 9,000 GB memory hours monthly (equivalent to 2 OCPUs and 12 GB continuously),
plus 200 GB combined boot/block storage. Existing resources consume this same
allocation. Confirm the account's actual remaining allowance and pricing screen
before creation. Do not choose paid shapes, trial-only resources, paid volume
performance upgrades, or a paid account upgrade. Capacity may be unavailable.
Oracle may reclaim idle free instances; maintain private off-server backups.

Allow SSH TCP 22 from the administrator's current public IP only. Allow TCP 80 and
443 for Caddy. Apply matching rules to the Oracle security list/NSG and the guest
firewall, preserving working SSH access. Keep TCP 8000 closed to the internet.
The API binds to loopback, so it cannot bypass the HTTPS proxy.

## Source and runtime installation

Use a fresh, reviewed source export or the private GitHub repository at a verified
commit. Source-only uploads contain no broker credentials, databases or sessions.
The following is a one-time installation on a dedicated Ubuntu 24.04 instance;
run only after connecting to that instance and verifying its SSH host fingerprint.
Never run these server commands on the Mac.

```sh
sudo apt-get update
sudo apt-get install -y python3.12 python3.12-venv unzip ca-certificates
sudo useradd --system --home-dir /var/lib/spicypips --shell /usr/sbin/nologin spicypips
sudo install -d -m 0755 /srv/spicy-pips/app
# Transfer the source-only zip privately, then extract it into this empty folder.
sudo unzip /tmp/spicy-pips-oracle-source.zip -d /srv/spicy-pips/app
cd /srv/spicy-pips/app
sudo python3.12 -m venv .venv
sudo .venv/bin/python -m pip install -r backend/requirements.txt
sudo install -d -o spicypips -g spicypips -m 0700 /var/lib/spicypips
sudo .venv/bin/python -c 'from pathlib import Path; from deploy.render_start import prepare_storage; prepare_storage(Path.cwd(), Path("/var/lib/spicypips"))'
sudo chown -R spicypips:spicypips /var/lib/spicypips
sudo install -d -m 0700 /etc/spicypips
sudo install -m 0600 deploy/oracle.env.example /etc/spicypips/api.env
sudo install -m 0644 deploy/spicy-pips-api.service /etc/systemd/system/spicy-pips-api.service
```

Fill `/etc/spicypips/api.env` privately with the existing Kite pair and Supabase
configuration. `PUBLIC_APP_URL` and `FRONTEND_ORIGINS` are the exact canonical
frontend origin. Keep owner browser setup disabled. Do not copy Mac filesystem
paths or Render-specific hostname settings. Leave the source tree root-owned and
readable to the service; only `/var/lib/spicypips` is writable at runtime.

`oracle_start.py` reuses the tested persistent-storage helpers and runs one
Uvicorn worker on `127.0.0.1:8000`. The service restarts after a failure and starts
after a reboot. It cannot write to the source checkout or access home folders.

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now spicy-pips-api
sudo systemctl status spicy-pips-api --no-pager
curl --fail http://127.0.0.1:8000/api/health
```

## HTTPS and frontend connection

Install Caddy using its official Debian/Ubuntu package instructions. Copy
`deploy/Caddyfile.oracle` to `/etc/caddy/Caddyfile`, replacing `api.example.com`
with the chosen backend hostname. A proposed hostname is `api.spicypips.com`;
check existing DNS before adding it. Point its DNS record at the Oracle server,
without modifying the existing website record during preparation. Validate with
`sudo caddy validate --config /etc/caddy/Caddyfile`, then reload Caddy.

Caddy accepts only `/api/*`, preserves cookies and response security headers, and
returns 404 for other paths. Its fixed loopback upstream Host does not expand the
application's trusted-host list. Browser requests still require an approved
Origin. It does not serve private application source or cache API responses.

Once the real Oracle HTTPS endpoint is healthy, configure Vercel:

```sh
python3 deploy/configure_vercel.py \
  --backend-url https://YOUR-ORACLE-BACKEND-HOST \
  --supabase-url https://YOUR-EXISTING-PROJECT.supabase.co
python3 deploy/configure_vercel.py --check
```

Push the public configuration to the existing private GitHub repository. The
Vercel project's Root Directory remains the repository root. Its existing Git
connection can then build and deploy. Do not release the `.invalid` placeholder.
Use the exact Vercel production hostname for preliminary tests, explicitly
allowing it on the backend and in the authentication provider when needed. Before
switching `spicypips.com`, verify that its Vercel project domain is attached, its
TLS certificate is ready, and both providers use the canonical frontend URL.

## Preserve data and validate before cutover

Runtime paths under `/var/lib/spicypips` are:

| Data | Path |
| --- | --- |
| Market cache and background jobs | `data_cache/` |
| Scan results | `results/` |
| Kite session | `private/kite_session.json` |
| Administrator database | `private/admin/access.sqlite3` |
| Users and profiles | `private/users/users.sqlite3` |
| Demo portfolio | `private/.myalgo_demo/portfolio.sqlite3` |
| Expiring authentication flows | `private/.kite_login_flows/` |

Take consistent SQLite backups before transferring existing accounts and
portfolios. Transfer privately over SSH to these paths and retain ownership and
permissions; do not put runtime data in GitHub. Stop writes during the final copy
to prevent divergent portfolios. Keep the Mac copy and backups. Reconnect Kite
on the new site rather than relying on a copied token.

Validate anonymous API rejection, administrator and Google sign-in, Kite
callback/cookies, two-user isolation, background scans, CSV downloads, private
file 404s, persistence across a service restart and a VM reboot, and SSH access.
Measure full-universe scan memory and disk use. Test rate limits through the
actual Vercel/Caddy proxy chain before opening the service to users; do not trust
arbitrary visitor-supplied forwarded headers. Set up private off-server backups
and test a restore. Local checks do not establish live Linux or Oracle behavior.

For later releases, prepare a separate checkout and environment, link the same
persistent folders before enabling the read-only service, and switch releases in
a controlled restart. Never overwrite or remove runtime data as part of a code
update. Database schema changes may require a compatible rollback strategy.

References checked on 18 November 2026:

- [Oracle Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
- [Oracle account verification](https://www.oracle.com/cloud/free/faq/)
- [Creating an instance](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/launchinginstance.htm)
- [Caddy installation](https://caddyserver.com/docs/install)
- [Caddy reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)

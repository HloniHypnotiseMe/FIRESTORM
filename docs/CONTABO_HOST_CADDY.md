# Contabo deployment with the existing host Caddy

This target uses the Ubuntu systemd Caddy service already serving C6 domains.
Do not start the standalone Caddy service in `compose.production.yml` on this host.
Do not publish PostgreSQL or the API to a public interface.

## Layout and boundaries

- Compose project: `firestorm`
- API: host loopback only, `127.0.0.1:18765`
- Host Caddy: `firestorm-api.c6group.co.za` proxies to the loopback API
- PostgreSQL: dedicated FIRESTORM container and named volume, private internal Docker network
- Worker: separate container attached to the private database network and a separate outbound bridge
- Database credentials: separate migrator, API, worker and administrator roles

The worker needs outbound internet access to fetch customer-requested pages. It is not attached to the host network. Existing application containers, databases, Caddy and Coolify are not modified by this Compose project.

## First deployment

Clone this repository to `/opt/c6group/repos/FIRESTORM`, create a protected
`.env.production` from `.env.production.example`, and set
`FIRESTORM_DOMAIN=firestorm-api.c6group.co.za`. Generate independent strong
hexadecimal passwords for the PostgreSQL owner and each FIRESTORM database role.
Keep the file out of Git and set mode 600.

Validate the Compose configuration, build the image, start PostgreSQL and apply
migrations/grants before starting the runtime:

```bash
cd /opt/c6group/repos/FIRESTORM
chmod 600 .env.production
docker compose --project-name firestorm --env-file .env.production -f compose.host-caddy.yml config --quiet
docker compose --project-name firestorm --env-file .env.production -f compose.host-caddy.yml build
docker compose --project-name firestorm --env-file .env.production -f compose.host-caddy.yml up -d postgres
docker compose --project-name firestorm --env-file .env.production -f compose.host-caddy.yml run --rm migrate
docker compose --project-name firestorm --env-file .env.production -f compose.host-caddy.yml run --rm grant-runtime
docker compose --project-name firestorm --env-file .env.production -f compose.host-caddy.yml up -d api worker
```

Install the Caddy site as an additive site file. First create the include directory
and confirm the main Caddyfile imports it. Do not overwrite the existing Caddyfile
or change existing site blocks. Add exactly one import directive if it is absent:

```caddyfile
import /etc/caddy/sites-enabled/*.caddy
```

Copy `deploy/host-caddy/firestorm.caddy` to
`/etc/caddy/sites-enabled/firestorm.caddy`, validate the full configuration,
then reload the existing systemd service:

```bash
install -d -m 0755 /etc/caddy/sites-enabled
install -m 0644 deploy/host-caddy/firestorm.caddy /etc/caddy/sites-enabled/firestorm.caddy
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl reload caddy
```

Only add the import directive after backing up `/etc/caddy/Caddyfile` and
confirming it is not already present. Validate before reloading. Caddy will obtain
the certificate using its configured ACME challenge; no Cloudflare Caddy module
or second public proxy is required.

## Acceptance checks

```bash
curl -fsS http://127.0.0.1:18765/health
curl -fsS http://127.0.0.1:18765/ready
curl -fsS https://firestorm-api.c6group.co.za/health
curl -fsS https://firestorm-api.c6group.co.za/ready
docker compose --project-name firestorm --env-file .env.production -f compose.host-caddy.yml ps
```

Expected readiness response: `{"status":"ready","database":"ok"}`.

Do not call the deployment live until both public HTTPS checks pass, the API and
worker are healthy, and a real authenticated job can be submitted, processed and
retrieved. Never print `.env.production` or credentials in terminal output.

## Routine operations

```bash
docker compose --project-name firestorm --env-file .env.production -f compose.host-caddy.yml logs --tail=100 api worker
docker compose --project-name firestorm --env-file .env.production -f compose.host-caddy.yml ps
```

Back up PostgreSQL to an encrypted off-host destination and test restores before
accepting production customer data. A Docker volume is not a backup.

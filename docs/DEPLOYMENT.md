# Production deployment

FIRESTORM includes a container deployment for a single VPS or Linux host. It runs PostgreSQL 16, the authenticated API, a separate worker, and Caddy for automatic HTTPS. The database is private to the Docker network; only ports 80 and 443 are published.

This is a deployment package. It does not connect to or deploy onto a VPS until an operator runs it on the target host and points DNS at that host.

## 1. Host prerequisites

- A Linux VPS with Docker Engine, Docker Compose v2, Git, and curl.
- A DNS A record for the API hostname pointing to the VPS public IPv4 address.
- Ports 80/tcp and 443/tcp open in the VPS firewall. Port 443/udp is optional for HTTP/3.
- Enough disk for PostgreSQL data and backups.

Do not publish PostgreSQL port 5432 or the API internal port 8000 to the public internet.

## 2. Create production credentials

From the repository root on the VPS:

```bash
cp .env.production.example .env.production
chmod 600 .env.production
openssl rand -hex 32
```

Generate independent random values for the PostgreSQL owner password and each of the four FIRESTORM role passwords (migrator, API, worker, administrator). Replace every placeholder in `.env.production`. In each database URL, use the exact same password as the matching role above it. Hexadecimal passwords avoid URL-encoding problems.

Set `FIRESTORM_DOMAIN` to the DNS name that points to this VPS. Keep `.env.production` out of Git and restrict access to it. For higher-security deployments, inject values from a secrets manager instead of a file.

## 3. Launch the stack

```bash
docker compose --env-file .env.production -f compose.production.yml up -d --build
docker compose --env-file .env.production -f compose.production.yml run --rm grant-runtime
docker compose --env-file .env.production -f compose.production.yml ps
```

On first startup, PostgreSQL creates the four separate roles, the migration service applies the schema, the grants service assigns permissions, the API and worker start with separate credentials, and Caddy obtains and renews the HTTPS certificate.

The API becomes healthy only when its PostgreSQL connection succeeds. `/health` is the liveness endpoint; `/ready` verifies database connectivity.

## 4. Verify the service

```bash
curl -fsS "https://YOUR_DOMAIN/health"
curl -fsS "https://YOUR_DOMAIN/ready"
docker compose --env-file .env.production -f compose.production.yml logs --tail=100 api worker migrate grant-runtime
```

Expected readiness response:

```json
{"status":"ready","database":"ok"}
```

Caddy handles TLS. Keep the API container on the private Docker network.

## 5. Provision the first customer

Run account commands through the dedicated, one-off operator service. The
administrator URL is injected into that container only; it is not present in
the API or worker service environments:

```bash
docker compose --env-file .env.production -f compose.host-caddy.yml \
  --profile operator run --rm --no-deps operator \
  accounts create "First customer"

docker compose --env-file .env.production -f compose.host-caddy.yml \
  --profile operator run --rm --no-deps operator \
  accounts key-create TENANT_ID "Production integration" \
  --scope jobs:read --scope jobs:write --scope jobs:cancel
```

Replace `TENANT_ID` with the account ID printed by the first command. The API
secret is displayed once. Store it in the customer secret manager; never put it
in source control, logs, tickets, or chat. The operator container exits and is
removed after each command.
The worker is already running as a separate service. Customer integrations submit jobs to `POST /v1/jobs` with the bearer key and retrieve results through `GET /v1/jobs/{job_id}`.

## 6. Operations

View logs:

```bash
docker compose --env-file .env.production -f compose.production.yml logs -f api worker
```

Create a database backup:

```bash
mkdir -p backups
docker compose --env-file .env.production -f compose.production.yml exec -T postgres \
  sh -c "pg_dump -U \"$POSTGRES_USER\" \"$POSTGRES_DB\"" > "backups/firestorm-$(date +%F-%H%M%S).sql"
```

Encrypt and move backups off the VPS. Schedule backups, monitor disk capacity, and perform restore drills before accepting important customer data. A persistent PostgreSQL volume is not itself a backup.

Update after pulling the approved main branch:

```bash
git pull --ff-only origin main
docker compose --env-file .env.production -f compose.production.yml up -d --build
```

## 7. Runtime boundaries

- The public API receives only `FIRESTORM_DATABASE_URL` and cannot bypass RLS.
- The worker receives only `FIRESTORM_WORKER_DATABASE_URL`; that role has `BYPASSRLS` because it must claim jobs across tenants.
- The migration service receives only `FIRESTORM_MIGRATION_DATABASE_URL`.
- The administrator URL is supplied only to the dedicated, one-off `operator` service (Compose profile `operator`); it is never part of the API or worker environment.
- The PostgreSQL bootstrap superuser is used only for initial role creation and operator backup tasks; it is not passed to API or worker containers.
- SQLite remains available for local development.

Before commercial launch, add host-level monitoring and alerting, encrypted off-host backups, tested restore procedures, resource limits, log retention, incident response, and target-specific crawl governance. See [POSTGRESQL.md](POSTGRESQL.md) for database permissions and runtime details.

## 8. Deploy from GitHub Actions

The repository includes a manual, SSH-based deployment workflow. It uses a pinned
SSH host key and does not print or commit the private key or production environment.

Create a GitHub environment named `production` and add these environment secrets:

- `FIRESTORM_VPS_HOST`: VPS IP address or hostname.
- `FIRESTORM_VPS_USER`: SSH user with Docker Compose access and write access to its home directory.
- `FIRESTORM_VPS_PORT`: optional SSH port; defaults to 22.
- `FIRESTORM_VPS_SSH_PRIVATE_KEY`: private SSH key for that user.
- `FIRESTORM_VPS_KNOWN_HOSTS`: verified SSH host-key line for the target VPS.
- `FIRESTORM_ENV_PRODUCTION`: complete contents of the protected `.env.production` file.

On the VPS, install Docker Engine, the Compose v2 plugin, Git, and curl; add the deployment user
to the Docker group, point DNS at the host, and open ports 80 and 443. Verify the VPS
SSH host-key fingerprint independently before saving its known-hosts entry.

Then open GitHub Actions, choose **FIRESTORM Production Deploy**, run the workflow
from `main`, and explicitly set the confirmation input to true. The workflow writes
the environment file with mode 600, fetches the current main branch, builds and
starts the Compose stack, and waits for the HTTPS readiness endpoint.

The deployment workflow is manual by design: merging code does not automatically
change the live production service.

## 8. Target deployment: Contabo Node 01 through C6

The selected C6 production target is Contabo Cloud VPS 8 Node 01. It already has a
shared deployment design in the `HloniHypnotiseMe/c6-deploy` repository, including
the public Caddy edge, Cloudflare DNS/proxy, and private PostgreSQL service.

**Use that shared stack on Node 01. Do not start this repository's standalone
`compose.production.yml` there**: the C6 Caddy service already owns public ports
80 and 443, and the shared PostgreSQL service is the approved database host.

The C6 deployment integration is tracked in
[ c6-deploy PR #10 ](https://github.com/HloniHypnotiseMe/c6-deploy/pull/10).
It adds a separate `firestorm` database, four restricted database roles, an
internal API network, a dedicated worker egress network, Cloudflare DNS-01 routing,
and host DOCKER-USER rules for Cloudflare-only ingress and worker egress filtering
([c6-deploy PR #12](https://github.com/HloniHypnotiseMe/c6-deploy/pull/12)).

On the provisioned host, the expected checkouts are:

- `/opt/c6-deploy`: shared C6 deployment definitions and protected `.env`.
- `/opt/c6group/repos/FIRESTORM`: this application repository.

The C6 `.env` holds the Cloudflare token, Firestorm domain, and independent
migrator/API/worker/admin database passwords. It remains on the VPS and is not
copied into the FIRESTORM repository or GitHub Actions. The VPS also needs its
read-only GitHub deploy key for the private `c6-deploy` repository configured as
described in [c6-deploy PR #11](https://github.com/HloniHypnotiseMe/c6-deploy/pull/11).

## 9. GitHub-driven Node 01 deployment

The manual workflow deploys the current FIRESTORM `main` branch through the C6
Compose stack. It does not overwrite the C6 `.env` file.

Create a GitHub environment named `production` and add these environment secrets:

- `FIRESTORM_VPS_HOST`: Contabo public IP or hostname.
- `FIRESTORM_VPS_USER`: SSH deployment user with Docker Compose access.
- `FIRESTORM_VPS_PORT`: optional SSH port; defaults to 22.
- `FIRESTORM_VPS_SSH_PRIVATE_KEY`: dedicated deployment SSH private key.
- `FIRESTORM_VPS_KNOWN_HOSTS`: independently verified SSH host-key line.

Verify the VPS host-key fingerprint independently before saving the known-hosts
entry. Do not paste SSH private keys or production credentials into chat.

After Node 01 is provisioned, the C6 stack is installed, the Firestorm source
checkout exists, DNS is configured, and the C6 `.env` is populated, open GitHub
Actions, choose **FIRESTORM Production Deploy**, run it from `main`, and set the
confirmation input to true. The workflow fetches FIRESTORM main, builds the API,
worker and Caddy services, reapplies database grants, then waits for the HTTPS
readiness endpoint.

The deployment workflow is manual. Merging application code does not automatically
change the live production service.

## 10. Current infrastructure status

The repository code, PostgreSQL runtime, standalone container package, C6 Node 01
integration, and GitHub deployment workflow are prepared. The Contabo Cloud VPS 8
Node 01 is not yet provisioned, so it has no public IP and no SSH destination.
DNS, TLS, live API traffic, host egress rules, and backup/restore cannot be verified
until the host exists. The service must remain **NOT LIVE** until those checks pass.

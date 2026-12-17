# PostgreSQL runtime

FIRESTORM can now use PostgreSQL for authenticated customer accounts, API-key
verification, durable job storage, and worker execution. SQLite remains the default
when `FIRESTORM_DATABASE_URL` is not configured.

## Install and migrate

```bash
pip install -e ".[postgres]"
export FIRESTORM_MIGRATION_DATABASE_URL="postgresql://firestorm_migrator:REDACTED@HOST:5432/DATABASE"
python -m firestorm.postgres_migrations
export FIRESTORM_DATABASE_URL="postgresql://firestorm_api:REDACTED@HOST:5432/DATABASE"
```

Run migrations with a dedicated schema-owner/migration credential, not with the
customer API or worker role. The migration runner takes a PostgreSQL advisory lock,
records applied versions, and applies each migration and its version record in one
transaction. It is safe to run repeatedly.

## Separate database roles

Use separate credentials for three runtime boundaries. The values below are role
names, not passwords; provision credentials in your secret manager.

**Customer API role** — set `FIRESTORM_DATABASE_URL`. It must not be a superuser
and must not have `BYPASSRLS`.

```sql
CREATE ROLE firestorm_api LOGIN NOSUPERUSER NOBYPASSRLS;
GRANT CONNECT ON DATABASE firestorm TO firestorm_api;
GRANT USAGE ON SCHEMA public TO firestorm_api;
GRANT SELECT, INSERT, UPDATE ON TABLE jobs TO firestorm_api;
GRANT EXECUTE ON FUNCTION firestorm_authenticate_api_key(TEXT, TEXT) TO firestorm_api;
```

The API role gets no direct access to `api_keys` or `tenants`. API-key lookup
runs through the migration-owned `SECURITY DEFINER` function, which returns only
the tenant ID, key ID, and scopes for an active, unexpired credential. The function
uses only `pg_catalog` as its search path, schema-qualifies the protected table, and has execution revoked from `PUBLIC`. Migration `0003_harden_api_key_auth_function.sql` applies this hardening to existing databases.

**Worker role** — set `FIRESTORM_WORKER_DATABASE_URL` only in the worker process.
The worker must claim jobs across tenants, so it needs `BYPASSRLS`; it must never
be used by the customer-facing API.

```sql
CREATE ROLE firestorm_worker LOGIN NOSUPERUSER BYPASSRLS;
GRANT CONNECT ON DATABASE firestorm TO firestorm_worker;
GRANT USAGE ON SCHEMA public TO firestorm_worker;
GRANT SELECT, INSERT, UPDATE ON TABLE jobs TO firestorm_worker;
```

**Trusted operator role** — set `FIRESTORM_ADMIN_DATABASE_URL` only in a one-off
operator process for account provisioning and key administration. It needs access
to `tenants` and `api_keys`. Never inject this credential into the long-running
public API or worker.

```sql
CREATE ROLE firestorm_admin LOGIN NOSUPERUSER NOBYPASSRLS;
GRANT CONNECT ON DATABASE firestorm TO firestorm_admin;
GRANT USAGE ON SCHEMA public TO firestorm_admin;
GRANT SELECT, INSERT, UPDATE ON TABLE tenants, api_keys TO firestorm_admin;
```

The migration owner must own the schema objects and retain migration privileges. Set its URL only as FIRESTORM_MIGRATION_DATABASE_URL.
Do not grant table ownership, superuser, or `BYPASSRLS` to the API role. Restrict
database network access to the application hosts and keep all connection URLs out
of source control.

## Tenant isolation

PostgreSQL row-level security is enabled and forced on `jobs`. Each customer job
operation sets `firestorm.tenant_id` transaction-locally from the verified API-key
principal. The store also includes an explicit tenant predicate on reads and
cancellation. The tenant ID is never accepted from request JSON or headers.

The worker uses atomic `FOR UPDATE SKIP LOCKED` queue claims. Lease heartbeats,
expiry recovery, cancellation, and completion are fenced by worker ID and lease
version. Remote-provider work is not automatically resubmitted after an expired
lease; it is marked for manual review to avoid duplicate external charges/actions.

## Runtime selection

- `FIRESTORM_DATABASE_URL`: authenticated API runtime; PostgreSQL when set.
- `FIRESTORM_WORKER_DATABASE_URL`: worker and trusted job CLI operations.
- `FIRESTORM_ADMIN_DATABASE_URL`: account and API-key CLI operations, supplied only to a one-off operator container in production.
- If these are absent, local CLI/API behavior continues to use SQLite.

Install the PostgreSQL extra in every runtime environment. Run migrations before
starting API or worker processes. Configure the three roles separately and test
connectivity with each role before routing customer traffic.

## Integration verification

The PostgreSQL CI job uses PostgreSQL 16 and tests migration repeatability, tenant
row isolation under a non-bypass role, API-key verification, authenticated customer
job submission/read/list/cancel boundaries, worker claiming, heartbeat, and fenced
completion. Production deployment still requires provisioned database roles,
managed credentials, TLS ingress, backups, restore testing, monitoring, and an
operational host; this code does not provision those infrastructure resources.


The recommended single-VPS deployment is packaged in [DEPLOYMENT.md](DEPLOYMENT.md). It provisions these roles, applies migrations, grants runtime permissions, runs the API and worker separately, and terminates public traffic through Caddy HTTPS.

# PostgreSQL runtime implementation

PostgreSQL is being introduced in controlled increments. The shared schema and
migration runner are in place. The API-key verification primitive is now available,
but the API, CLI account commands, job store, and worker still use SQLite until the
remaining PostgreSQL stores and end-to-end cutover tests are complete.

## Install and migrate

Install the optional driver and run the versioned schema migrations:

```bash
pip install -e ".[postgres]"
export FIRESTORM_DATABASE_URL="postgresql://USER:PASSWORD@HOST:5432/DATABASE"
python -m firestorm.postgres_migrations
```

On Windows Git Bash, set the environment variable with `export` in the current
terminal. Keep credentials in a secret manager or protected environment file; never
commit a database URL containing a password.

Migrations are numbered SQL files packaged under `firestorm/migrations/`. The
runner uses a PostgreSQL advisory lock, records applied versions in
`firestorm_schema_migrations`, and applies each migration and its version record
in one transaction. It is safe to run repeatedly and serializes concurrent runners.

## API-key verification

Migration `0002_secure_api_key_authentication.sql` adds
`firestorm_authenticate_api_key(key_id, secret_hash)`. It returns only the tenant,
key ID, and scopes for a matching, unrevoked, unexpired credential. It never returns
the stored digest. The function is `SECURITY DEFINER` with a fixed search path, and
execution is revoked from `PUBLIC` by default.

After creating a dedicated API runtime role, grant only the function permission:

```sql
GRANT EXECUTE ON FUNCTION firestorm_authenticate_api_key(TEXT, TEXT) TO firestorm_api;
```

Do not grant the public API role direct access to the full `api_keys` table. The
runtime role still needs separately scoped permissions for tenant-owned job
operations; those grants and stores are not yet implemented by this increment.

## Tenant isolation

The initial schema includes tenants, hashed API-key metadata, and durable jobs.
Job rows have a foreign key to their tenant and PostgreSQL row-level security (RLS)
is both enabled and forced. Customer-facing database transactions must set the
authenticated tenant ID locally before reading or writing jobs:

```sql
SELECT set_config('firestorm.tenant_id', 'AUTHENTICATED_TENANT_ID', TRUE);
```

The value must come from the verified API-key principal, never from request JSON,
query parameters, or a caller-controlled header. Use transaction-local configuration
so a pooled connection cannot retain one customer's identity for another request.
With no tenant context, the RLS policy exposes no job rows.

Workers need cross-tenant queue access to claim and execute work. Provision a
separate, tightly controlled worker database role with PostgreSQL `BYPASSRLS`;
do not give that role to the public API process. Keep migration ownership separate
from both runtime roles where practical. Restrict network access and credentials
to the minimum required services.

## Remaining runtime work

The API, CLI account commands, job store, and worker still select SQLite. The
remaining implementation must provide PostgreSQL-backed tenant and API-key
management, tenant-scoped job CRUD, atomic cross-tenant worker claims, leases,
heartbeats, fencing, cancellation, recovery, and full API/worker integration tests.
SQLite remains the default local-development backend. No production database
credentials, runtime roles, or deployment environment are provisioned by this code.

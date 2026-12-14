# PostgreSQL foundation

The PostgreSQL schema is the first step toward shared, multi-customer storage. It is
not yet the active runtime database: the current API, CLI, authentication store, job
store, and worker continue to use SQLite until their PostgreSQL implementations and
migration/cutover tests are complete.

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

## Current boundary and next work

This change adds and CI-tests the schema and migration mechanism only. It does not
switch FIRESTORM's API or worker to PostgreSQL, provide a SQLite-to-PostgreSQL data
copy, or establish production database credentials/roles. Those are separate
acceptance steps. The next implementation increment is a shared persistence
interface and PostgreSQL-backed auth/job stores, including tenant-scoped
transactions, atomic worker claims, leases, cancellation, and recovery.

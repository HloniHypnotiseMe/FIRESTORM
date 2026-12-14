-- Initial shared PostgreSQL schema for FIRESTORM.
-- Customer-facing job access is protected by row-level security. The application
-- role must set firestorm.tenant_id transaction-locally; worker roles are
-- separately provisioned with BYPASSRLS by the deployment operator.

CREATE TABLE tenants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE api_keys (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    secret_hash CHAR(64) NOT NULL,
    scopes TEXT[] NOT NULL CHECK (cardinality(scopes) > 0),
    created_at TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ
);

CREATE INDEX idx_api_keys_tenant_created
    ON api_keys (tenant_id, created_at DESC);

CREATE TABLE jobs (
    id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
    url TEXT NOT NULL,
    provider TEXT,
    status TEXT NOT NULL CHECK (
        status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')
    ),
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    result_json JSONB,
    error TEXT,
    cancellation_requested BOOLEAN NOT NULL DEFAULT FALSE,
    worker_id TEXT,
    heartbeat_at TIMESTAMPTZ,
    lease_expires_at TIMESTAMPTZ,
    lease_version BIGINT NOT NULL DEFAULT 0 CHECK (lease_version >= 0)
);

CREATE INDEX idx_jobs_status_created ON jobs (status, created_at, id);
CREATE INDEX idx_jobs_lease ON jobs (status, lease_expires_at);
CREATE INDEX idx_jobs_tenant_created ON jobs (tenant_id, created_at DESC, id DESC);

-- Preserve the existing local/operator namespace when moving data or running
-- local administrative jobs against PostgreSQL.
INSERT INTO tenants (id, name, created_at)
VALUES ('local', 'Local operator', CURRENT_TIMESTAMP)
ON CONFLICT (id) DO NOTHING;

ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs FORCE ROW LEVEL SECURITY;

CREATE POLICY jobs_tenant_isolation ON jobs
    USING (tenant_id = NULLIF(current_setting('firestorm.tenant_id', TRUE), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('firestorm.tenant_id', TRUE), ''));

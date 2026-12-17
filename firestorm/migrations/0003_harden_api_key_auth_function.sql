-- Harden the SECURITY DEFINER lookup against object shadowing.
-- Every non-catalog object is schema-qualified and the function search_path
-- contains only pg_catalog.
CREATE OR REPLACE FUNCTION firestorm_authenticate_api_key(
    p_key_id TEXT,
    p_secret_hash TEXT
)
RETURNS TABLE (
    tenant_id TEXT,
    api_key_id TEXT,
    scopes TEXT[]
)
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
    SELECT key_row.tenant_id, key_row.id, key_row.scopes
    FROM public.api_keys AS key_row
    WHERE key_row.id = p_key_id
      AND key_row.secret_hash = p_secret_hash
      AND key_row.revoked_at IS NULL
      AND (key_row.expires_at IS NULL OR key_row.expires_at > CURRENT_TIMESTAMP)
    LIMIT 1;
$$;

REVOKE ALL ON FUNCTION firestorm_authenticate_api_key(TEXT, TEXT) FROM PUBLIC;

COMMENT ON FUNCTION firestorm_authenticate_api_key(TEXT, TEXT) IS
    'Verifies an API-key digest and returns only the active authenticated principal. Fixed pg_catalog search_path; grant EXECUTE only to the API runtime role.';

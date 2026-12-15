-- Secure API-key lookup without exposing the api_keys table to customer runtime roles.
-- The function returns a principal only after the supplied digest matches an active key.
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
SET search_path = pg_catalog, public
AS $$
    SELECT key_row.tenant_id, key_row.id, key_row.scopes
    FROM public.api_keys AS key_row
    WHERE key_row.id = p_key_id
      AND key_row.secret_hash = p_secret_hash
      AND key_row.revoked_at IS NULL
      AND (key_row.expires_at IS NULL OR key_row.expires_at > CURRENT_TIMESTAMP)
    LIMIT 1;
$$;

-- Do not make credential verification callable by arbitrary database roles.
REVOKE ALL ON FUNCTION firestorm_authenticate_api_key(TEXT, TEXT) FROM PUBLIC;

COMMENT ON FUNCTION firestorm_authenticate_api_key(TEXT, TEXT) IS
    'Verifies an API-key digest and returns only the active authenticated principal. Grant EXECUTE to the API runtime role.';

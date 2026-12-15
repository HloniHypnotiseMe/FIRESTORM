GRANT USAGE ON SCHEMA public TO firestorm_api, firestorm_worker, firestorm_admin;

GRANT SELECT, INSERT, UPDATE ON TABLE jobs TO firestorm_api;
GRANT EXECUTE ON FUNCTION firestorm_authenticate_api_key(TEXT, TEXT) TO firestorm_api;

GRANT SELECT, INSERT, UPDATE ON TABLE jobs TO firestorm_worker;

GRANT SELECT, INSERT, UPDATE ON TABLE tenants, api_keys TO firestorm_admin;

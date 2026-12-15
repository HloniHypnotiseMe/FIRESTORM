#!/usr/bin/env bash
set -euo pipefail

: "${FIRESTORM_MIGRATOR_PASSWORD:?FIRESTORM_MIGRATOR_PASSWORD is required}"
: "${FIRESTORM_API_PASSWORD:?FIRESTORM_API_PASSWORD is required}"
: "${FIRESTORM_WORKER_PASSWORD:?FIRESTORM_WORKER_PASSWORD is required}"
: "${FIRESTORM_ADMIN_PASSWORD:?FIRESTORM_ADMIN_PASSWORD is required}"

psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    --set=db_name="$POSTGRES_DB" \
    --set=migrator_password="$FIRESTORM_MIGRATOR_PASSWORD" \
    --set=api_password="$FIRESTORM_API_PASSWORD" \
    --set=worker_password="$FIRESTORM_WORKER_PASSWORD" \
    --set=admin_password="$FIRESTORM_ADMIN_PASSWORD" <<'SQL'
SELECT format(
    'CREATE ROLE firestorm_migrator LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS',
    :'migrator_password'
)\n\gexec
SELECT format(
    'CREATE ROLE firestorm_api LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS',
    :'api_password'
)\n\gexec
SELECT format(
    'CREATE ROLE firestorm_worker LOGIN PASSWORD %L NOSUPERUSER BYPASSRLS',
    :'worker_password'
)\n\gexec
SELECT format(
    'CREATE ROLE firestorm_admin LOGIN PASSWORD %L NOSUPERUSER NOBYPASSRLS',
    :'admin_password'
)\n\gexec

GRANT CONNECT ON DATABASE :"db_name"
    TO firestorm_migrator, firestorm_api, firestorm_worker, firestorm_admin;
GRANT USAGE, CREATE ON SCHEMA public TO firestorm_migrator;
SQL

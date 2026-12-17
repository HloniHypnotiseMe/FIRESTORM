from pathlib import Path


def test_api_key_auth_function_uses_locked_down_search_path():
    migration = (
        Path(__file__).parents[1]
        / "firestorm"
        / "migrations"
        / "0003_harden_api_key_auth_function.sql"
    )
    sql = migration.read_text(encoding="utf-8").lower()

    assert "security definer" in sql
    assert "set search_path = pg_catalog" in sql
    assert "from public.api_keys" in sql
    assert (
        "revoke all on function firestorm_authenticate_api_key(text, text) from public"
        in sql
    )
    assert "set search_path = pg_catalog, public" not in sql

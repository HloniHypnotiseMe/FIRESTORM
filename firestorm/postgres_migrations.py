"""Apply ordered PostgreSQL schema migrations for FIRESTORM.

This is the schema foundation only. The current CLI/API stores still use SQLite;
switching runtime traffic to PostgreSQL is a later, separately tested step.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).with_name("migrations")
MIGRATION_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
LOCK_ID = 7_314_202_612_14


def migration_files() -> list[tuple[int, Path]]:
    """Return numbered SQL migrations in deterministic order."""
    files = []
    for path in MIGRATIONS_DIR.glob("*.sql"):
        match = MIGRATION_NAME.fullmatch(path.name)
        if match:
            files.append((int(match.group(1)), path))
    files.sort(key=lambda item: item[0])
    versions = [version for version, _ in files]
    if len(versions) != len(set(versions)):
        raise RuntimeError("Duplicate PostgreSQL migration version")
    return files


def apply_migrations(database_url: str) -> list[str]:
    """Apply unapplied migrations atomically; safe to run more than once."""
    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL support requires: pip install 'FIRESTORM[postgres]'"
        ) from exc

    applied_now: list[str] = []
    with psycopg.connect(database_url, autocommit=True) as connection:
        connection.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS firestorm_schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            existing = {
                row[0]
                for row in connection.execute(
                    "SELECT version FROM firestorm_schema_migrations"
                ).fetchall()
            }
            for version, path in migration_files():
                if version in existing:
                    continue
                sql = path.read_text(encoding="utf-8")
                with connection.transaction():
                    connection.execute(sql, prepare=False)
                    connection.execute(
                        "INSERT INTO firestorm_schema_migrations (version, name) "
                        "VALUES (%s, %s)",
                        (version, path.name),
                    )
                applied_now.append(path.name)
        finally:
            connection.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))
    return applied_now


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply FIRESTORM PostgreSQL migrations")
    parser.add_argument(
        "--database-url",
        default=None,
        help="PostgreSQL connection URL (defaults to FIRESTORM_MIGRATION_DATABASE_URL)",
    )
    args = parser.parse_args()
    import os

    database_url = (
        args.database_url
        or os.getenv("FIRESTORM_MIGRATION_DATABASE_URL")
        or os.getenv("FIRESTORM_DATABASE_URL")
    )
    if not database_url:
        parser.error("Set FIRESTORM_MIGRATION_DATABASE_URL or pass --database-url")
    applied = apply_migrations(database_url)
    if applied:
        print("Applied: " + ", ".join(applied))
    else:
        print("PostgreSQL schema is up to date")


if __name__ == "__main__":
    main()

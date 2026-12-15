"""Small, safe PostgreSQL runtime primitives.

These helpers do not select PostgreSQL for the API or worker. Runtime callers
must opt in explicitly and establish tenant context inside each transaction.
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any


def connect(database_url: str | None = None) -> Any:
    """Open PostgreSQL using an explicit URL or FIRESTORM_DATABASE_URL."""
    resolved_url = database_url or os.getenv("FIRESTORM_DATABASE_URL")
    if not resolved_url:
        raise ValueError("Set FIRESTORM_DATABASE_URL before opening PostgreSQL")
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL support requires: pip install 'FIRESTORM[postgres]'"
        ) from exc
    return psycopg.connect(resolved_url, row_factory=dict_row)


@contextmanager
def tenant_transaction(connection: Any, tenant_id: str) -> Iterator[Any]:
    """Run work with transaction-local RLS context from a verified tenant identity."""
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise ValueError("A non-empty authenticated tenant_id is required")
    with connection.transaction():
        connection.execute(
            "SELECT set_config('firestorm.tenant_id', %s, TRUE)", (tenant_id,)
        )
        yield connection

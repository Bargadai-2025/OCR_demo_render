"""PostgreSQL access for login accounts and approved documents."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from app.config import settings


class DatabaseNotConfiguredError(RuntimeError):
    pass


def database_configured() -> bool:
    return bool(settings.database_url)


@contextmanager
def connect() -> Iterator["psycopg.Connection"]:
    """One connection per unit of work. Commits on success, rolls back on any error."""
    if not database_configured():
        raise DatabaseNotConfiguredError("DATABASE_URL is not set.")
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(settings.database_url, row_factory=dict_row, connect_timeout=10) as conn:
        yield conn

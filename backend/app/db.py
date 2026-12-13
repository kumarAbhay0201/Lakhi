"""Neon Postgres connection pool.

The pool is opened lazily on first use so that importing the app (and running
tests that do not touch the database) never needs a connection string, and so
it works in serverless runtimes where lifespan hooks may not run.

Use Neon's *pooled* connection string (PgBouncer, transaction mode). That mode
does not support server-side prepared statements, so they are disabled.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import get_settings

_pool: ConnectionPool | None = None
_pool_lock = Lock()


class DatabaseNotConfiguredError(RuntimeError):
    """Raised when DATABASE_URL is not set."""


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is not None:
        return _pool
    with _pool_lock:
        if _pool is None:
            settings = get_settings()
            if not settings.database_url:
                raise DatabaseNotConfiguredError("DATABASE_URL is not configured.")
            pool = ConnectionPool(
                conninfo=settings.database_url,
                min_size=1,
                max_size=settings.database_pool_max_size,
                timeout=settings.database_connect_timeout_seconds,
                kwargs={"row_factory": dict_row, "prepare_threshold": None},
                open=False,
            )
            pool.open()
            _pool = pool
    return _pool


def close_pool() -> None:
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None


@contextmanager
def connection() -> Iterator[psycopg.Connection]:
    """Borrow a connection. Commits on success, rolls back on error."""
    with get_pool().connection() as conn:
        yield conn

"""PostgreSQL connection helpers.

This module owns the database connection lifecycle. HTTP endpoints should use
database_connection() so commit, rollback and close are handled consistently;
translating database errors into HTTP responses belongs in main.py.
"""

from __future__ import annotations

from contextlib import contextmanager

import psycopg2

from .config import load_database_settings


READINESS_CONNECT_TIMEOUT_SECONDS = 2


def _connect(settings, **kwargs):
    return psycopg2.connect(
        host=settings.host,
        port=settings.port,
        database=settings.name,
        user=settings.user,
        password=settings.password,
        **kwargs,
    )


def get_connection():
    """Create and return a PostgreSQL database connection."""
    return _connect(load_database_settings())


def check_database_readiness() -> None:
    """Confirm the database can be reached without doing application work.

    A short connect timeout stops a dead database from hanging readiness checks.
    """
    connection = _connect(
        load_database_settings(),
        connect_timeout=READINESS_CONNECT_TIMEOUT_SECONDS,
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    finally:
        connection.close()


@contextmanager
def database_connection():
    """Yield a connection, committing on success and rolling back on error.

    get_connection() is deliberately outside the try block: if a connection
    cannot be created there is nothing to roll back or close.
    """
    connection = get_connection()
    try:
        yield connection
    except BaseException:
        try:
            connection.rollback()
        except psycopg2.Error:
            # Preserve the original failure; a failed rollback must not mask it.
            pass
        raise
    else:
        connection.commit()
    finally:
        connection.close()

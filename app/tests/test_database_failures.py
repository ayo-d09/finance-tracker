"""Tests for database error translation and connection lifecycle.

These tests use fakes on purpose: they verify failure behaviour without needing
a running PostgreSQL server.
"""

from contextlib import contextmanager
from datetime import date

import psycopg2
import pytest
from fastapi.testclient import TestClient

from app.src import main
from app.src.config import ConfigurationError
from app.src.database import database_connection


client = TestClient(main.app)

VALID_ENTRY = {
    "amount": 100,
    "type": "income",
    "description": "failure test",
    "date": str(date(2026, 12, 2)),
}


class FakeCursor:
    def __init__(self, result=None):
        self.result = result

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, query, params=None):
        self.query = query
        self.params = params

    def fetchone(self):
        return self.result

    def fetchall(self):
        return [self.result] if self.result is not None else []


class FakeConnection:
    def __init__(self, result=None):
        self.result = result
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def cursor(self, **kwargs):
        self.cursor_kwargs = kwargs
        return FakeCursor(self.result)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


@contextmanager
def failing_connection(error):
    raise error
    yield  # pragma: no cover - unreachable, but required by contextmanager


def use_failing_connection(monkeypatch, error):
    monkeypatch.setattr(main, "database_connection", lambda: failing_connection(error))


def test_database_connection_commits_and_closes_on_success(monkeypatch):
    connection = FakeConnection()
    monkeypatch.setattr("app.src.database.get_connection", lambda: connection)

    with database_connection() as yielded:
        assert yielded is connection

    assert connection.committed is True
    assert connection.closed is True
    assert connection.rolled_back is False


def test_database_connection_rolls_back_and_closes_on_error(monkeypatch):
    connection = FakeConnection()
    monkeypatch.setattr("app.src.database.get_connection", lambda: connection)

    with pytest.raises(RuntimeError, match="boom"):
        with database_connection():
            raise RuntimeError("boom")

    assert connection.rolled_back is True
    assert connection.closed is True
    assert connection.committed is False


def test_failed_rollback_does_not_mask_original_error(monkeypatch):
    class BrokenRollbackConnection(FakeConnection):
        def rollback(self):
            raise psycopg2.Error("rollback failed")

    connection = BrokenRollbackConnection()
    monkeypatch.setattr("app.src.database.get_connection", lambda: connection)

    with pytest.raises(RuntimeError, match="boom"):
        with database_connection():
            raise RuntimeError("boom")

    assert connection.closed is True


def test_failed_commit_still_closes_connection(monkeypatch):
    class BrokenCommitConnection(FakeConnection):
        def commit(self):
            raise psycopg2.Error("commit failed")

    connection = BrokenCommitConnection()
    monkeypatch.setattr("app.src.database.get_connection", lambda: connection)

    with pytest.raises(psycopg2.Error, match="commit failed"):
        with database_connection():
            pass

    assert connection.closed is True
    assert connection.rolled_back is False


def test_connection_creation_failure_has_nothing_to_clean_up(monkeypatch):
    def fail_to_connect():
        raise psycopg2.OperationalError("connection refused")

    monkeypatch.setattr("app.src.database.get_connection", fail_to_connect)

    with pytest.raises(psycopg2.OperationalError, match="connection refused"):
        with database_connection():
            pytest.fail("the body must not run without a connection")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/entries"),
        ("get", "/entries"),
        ("put", "/entries/1"),
        ("delete", "/entries/1"),
        ("get", "/summary"),
    ],
)
def test_operational_error_returns_503(monkeypatch, method, path):
    use_failing_connection(
        monkeypatch,
        psycopg2.OperationalError("connection refused"),
    )
    kwargs = {"json": VALID_ENTRY} if method in {"post", "put"} else {}

    response = getattr(client, method)(path, **kwargs)

    assert response.status_code == 503
    assert response.json() == {"detail": "Database is temporarily unavailable."}


def test_configuration_error_returns_500(monkeypatch):
    use_failing_connection(
        monkeypatch,
        ConfigurationError("Missing database environment variables: DB_HOST"),
    )

    response = client.get("/entries")

    assert response.status_code == 500
    assert response.json() == {"detail": "Database configuration is invalid."}


def test_other_database_error_returns_500(monkeypatch):
    use_failing_connection(monkeypatch, psycopg2.Error("undefined table"))

    response = client.get("/summary")

    assert response.status_code == 500
    assert response.json() == {"detail": "Database operation failed."}


def test_health_does_not_require_a_database(monkeypatch):
    use_failing_connection(
        monkeypatch,
        psycopg2.OperationalError("connection refused"),
    )

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_missing_entry_still_returns_404_and_rolls_back(monkeypatch):
    connection = FakeConnection(result=None)
    monkeypatch.setattr("app.src.database.get_connection", lambda: connection)

    response = client.put("/entries/99999", json=VALID_ENTRY)

    assert response.status_code == 404
    assert response.json() == {"detail": "Entry not found."}
    assert connection.rolled_back is True
    assert connection.committed is False
    assert connection.closed is True

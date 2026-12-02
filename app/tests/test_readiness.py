"""Tests for liveness (/health) and readiness (/ready)."""

import psycopg2
import pytest
from fastapi.testclient import TestClient

from app.src import database, main
from app.src.config import ConfigurationError


client = TestClient(main.app)


class FakeCursor:
    def __init__(self):
        self.query = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, query, params=None):
        self.query = query

    def fetchone(self):
        return (1,)


class FakeConnection:
    def __init__(self):
        self.closed = False
        self.cursor_obj = FakeCursor()

    def cursor(self, **kwargs):
        return self.cursor_obj

    def close(self):
        self.closed = True


def test_readiness_check_returns_200_when_database_is_reachable(monkeypatch):
    monkeypatch.setattr(main, "check_database_readiness", lambda: None)

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readiness_check_returns_503_when_database_is_unavailable(monkeypatch):
    def fail():
        raise psycopg2.OperationalError("connection refused")

    monkeypatch.setattr(main, "check_database_readiness", fail)

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database is temporarily unavailable."}


def test_readiness_check_returns_500_for_bad_configuration(monkeypatch):
    def fail():
        raise ConfigurationError("Missing database environment variables: DB_HOST")

    monkeypatch.setattr(main, "check_database_readiness", fail)

    response = client.get("/ready")

    assert response.status_code == 500
    assert response.json() == {"detail": "Database configuration is invalid."}


def test_health_stays_alive_when_readiness_fails(monkeypatch):
    def fail():
        raise psycopg2.OperationalError("connection refused")

    monkeypatch.setattr(main, "check_database_readiness", fail)

    assert client.get("/ready").status_code == 503
    assert client.get("/health").json() == {"status": "ok"}


def test_check_database_readiness_runs_select_one_with_short_timeout(monkeypatch):
    connection = FakeConnection()
    captured = {}

    def fake_connect(settings, **kwargs):
        captured.update(kwargs)
        return connection

    monkeypatch.setattr(database, "load_database_settings", lambda: object())
    monkeypatch.setattr(database, "_connect", fake_connect)

    database.check_database_readiness()

    assert connection.cursor_obj.query == "SELECT 1"
    assert connection.closed is True
    assert captured["connect_timeout"] == database.READINESS_CONNECT_TIMEOUT_SECONDS

"""Test configuration and shared fixtures.

Unit tests should not need a database. Integration tests must run against an
explicit test database, never against the app's regular DB_* configuration.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest


# Allow `pytest` from the repository root to import `app.*` consistently.
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.src.config import (  # noqa: E402
    ConfigurationError,
    TEST_DB_VARS,
    load_test_database_settings,
)


def _marker_expression(config: pytest.Config) -> str:
    return (config.getoption("-m") or "").strip()


def _integration_excluded(config: pytest.Config) -> bool:
    return "not integration" in _marker_expression(config)


def _integration_requested(config: pytest.Config) -> bool:
    expression = _marker_expression(config)
    if not expression or _integration_excluded(config):
        return False
    return "integration" in expression


def _integration_required() -> bool:
    value = os.getenv("RUN_INTEGRATION", "").strip().lower()
    return value in {"1", "true", "yes"}


def _missing_test_db_vars() -> list[str]:
    return [name for name in TEST_DB_VARS if not os.getenv(name)]


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    integration_items = [item for item in items if "integration" in item.keywords]
    if not integration_items or _integration_excluded(config):
        return

    missing = _missing_test_db_vars()
    if not missing:
        return

    reason = (
        "Integration tests require TEST_DB_* environment variables: "
        + ", ".join(missing)
    )
    if _integration_requested(config) or _integration_required():
        raise pytest.UsageError(reason)

    skip = pytest.mark.skip(reason=reason)
    for item in integration_items:
        item.add_marker(skip)


def _assert_safe_test_database() -> dict[str, str]:
    try:
        settings = load_test_database_settings()
    except ConfigurationError as error:
        raise pytest.UsageError(str(error)) from error

    return {
        "TEST_DB_HOST": settings.host,
        "TEST_DB_PORT": str(settings.port),
        "TEST_DB_NAME": settings.name,
        "TEST_DB_USER": settings.user,
        "TEST_DB_PASSWORD": settings.password,
    }


@pytest.fixture(scope="session")
def test_db_settings() -> dict[str, str]:
    return _assert_safe_test_database()


@pytest.fixture(scope="session")
def integration_db(test_db_settings: dict[str, str]):
    import psycopg2

    from app.src.init_db import CREATE_TABLE_SQL

    connection = psycopg2.connect(
        host=test_db_settings["TEST_DB_HOST"],
        port=int(test_db_settings["TEST_DB_PORT"]),
        database=test_db_settings["TEST_DB_NAME"],
        user=test_db_settings["TEST_DB_USER"],
        password=test_db_settings["TEST_DB_PASSWORD"],
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(CREATE_TABLE_SQL)
        connection.commit()
        yield test_db_settings
    finally:
        connection.close()


@pytest.fixture
def db_connection(integration_db: dict[str, str]):
    import psycopg2

    connection = psycopg2.connect(
        host=integration_db["TEST_DB_HOST"],
        port=int(integration_db["TEST_DB_PORT"]),
        database=integration_db["TEST_DB_NAME"],
        user=integration_db["TEST_DB_USER"],
        password=integration_db["TEST_DB_PASSWORD"],
    )
    try:
        yield connection
    finally:
        connection.close()

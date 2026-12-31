"""Application configuration loaded from environment variables.

The DB_* variables form the canonical database contract. Later milestones will
inject these from a Kubernetes Secret or another secret store, so all code
should read database settings through this module instead of calling os.getenv
directly.

For file-mounted secrets (such as AWS Secrets Store CSI driver with rotating
RDS credentials), DB_PASSWORD_FILE may be set instead of DB_PASSWORD. The file
is read on every call to load_database_settings() so rotated passwords are
picked up on the next connection without restarting the process.

Tests may also provide TEST_DB_* variables; they take precedence so the app
under test connects to the isolated test database instead of the developer's
default DB_* settings.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REQUIRED_DB_VARS = (
    "DB_HOST",
    "DB_PORT",
    "DB_NAME",
    "DB_USER",
    "DB_PASSWORD",
)
DB_PASSWORD_FILE_VAR = "DB_PASSWORD_FILE"


class ConfigurationError(ValueError):
    """Raised when required configuration is missing or invalid."""


def _load_env() -> None:
    """Load .env from the repository root for local development.

    load_dotenv does not override variables already present in the process
    environment, so real deployment configuration wins over .env values.
    """
    env_path = Path(__file__).resolve().parents[2] / ".env"
    load_dotenv(dotenv_path=env_path)


@dataclass(frozen=True)
class DatabaseSettings:
    host: str
    port: int
    name: str
    user: str
    password: str


TEST_DB_VARS = (
    "TEST_DB_HOST",
    "TEST_DB_PORT",
    "TEST_DB_NAME",
    "TEST_DB_USER",
    "TEST_DB_PASSWORD",
)


def _read_password_file(path_value: str, label: str, var_name: str) -> str:
    try:
        raw_password = Path(path_value).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigurationError(
            f"Invalid {label} environment variable: {var_name} could not be read"
        ) from exc

    password = raw_password.rstrip("\r\n")
    if not password.strip():
        raise ConfigurationError(
            f"Invalid {label} environment variable: {var_name} is empty"
        )

    return password


def _settings_from_env(
    names: tuple[str, ...],
    label: str,
    password_file_var: str | None = None,
) -> DatabaseSettings:
    host_var, port_var, name_var, user_var, password_var = names
    host = os.getenv(host_var)
    port_raw = os.getenv(port_var)
    name = os.getenv(name_var)
    user = os.getenv(user_var)
    password = os.getenv(password_var)
    password_file = os.getenv(password_file_var) if password_file_var else None

    if password and password_file:
        raise ConfigurationError(
            f"Invalid {label} configuration: set only one of "
            f"{password_var} or {password_file_var}"
        )

    missing = [
        var_name
        for var_name, value in (
            (host_var, host),
            (port_var, port_raw),
            (name_var, name),
            (user_var, user),
        )
        if not value
    ]
    if not password and not password_file:
        if password_file_var:
            missing.append(f"{password_var} (or {password_file_var})")
        else:
            missing.append(password_var)
    if missing:
        raise ConfigurationError(
            f"Missing {label} environment variables: {', '.join(missing)}"
        )

    try:
        port = int(port_raw)
    except ValueError as exc:
        raise ConfigurationError(
            f"Invalid {label} environment variable: {port_var} must be an integer"
        ) from exc

    if not 1 <= port <= 65535:
        raise ConfigurationError(
            f"Invalid {label} environment variable: "
            f"{port_var} must be between 1 and 65535"
        )

    if password_file:
        password = _read_password_file(password_file, label, password_file_var)

    return DatabaseSettings(
        host=host,
        port=port,
        name=name,
        user=user,
        password=password,
    )


def load_test_database_settings() -> DatabaseSettings:
    """Validate TEST_DB_* and guard against pointing tests at a real database."""
    _load_env()
    settings = _settings_from_env(TEST_DB_VARS, "test database")

    if "test" not in settings.name.lower():
        raise ConfigurationError(
            "Refusing to use TEST_DB_*: TEST_DB_NAME must contain 'test'."
        )
    app_db_name = os.getenv("DB_NAME")
    if app_db_name and app_db_name == settings.name:
        raise ConfigurationError(
            "Refusing to use TEST_DB_*: TEST_DB_NAME matches DB_NAME."
        )

    return settings


def load_database_settings() -> DatabaseSettings:
    """Validate and return database settings from the environment.

    Raises ConfigurationError with the missing or invalid variable names. It
    does not include secret values in the error message.

    If any TEST_DB_* variable is set, the full TEST_DB_* contract is used
    instead. This lets a test process point the app at a disposable database
    without changing application code.
    """
    _load_env()

    if any(os.getenv(name) for name in TEST_DB_VARS):
        return load_test_database_settings()

    return _settings_from_env(
        REQUIRED_DB_VARS,
        "database",
        password_file_var=DB_PASSWORD_FILE_VAR,
    )

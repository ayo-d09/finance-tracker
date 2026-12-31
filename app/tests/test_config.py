import pytest

from app.src import config
from app.src.config import (
    ConfigurationError,
    DatabaseSettings,
    TEST_DB_VARS,
    load_database_settings,
)


VALID_ENV = {
    "DB_HOST": "localhost",
    "DB_PORT": "5432",
    "DB_NAME": "financetracker",
    "DB_USER": "financeadmin",
    "DB_PASSWORD": "local-test-password",
}


@pytest.fixture
def clean_env(monkeypatch):
    """Isolate config tests from the real .env file and the process environment."""
    monkeypatch.setattr(config, "load_dotenv", lambda **_: None)
    for name in (*config.REQUIRED_DB_VARS, config.DB_PASSWORD_FILE_VAR, *TEST_DB_VARS):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def set_env(monkeypatch, **overrides):
    values = {**VALID_ENV, **overrides}
    for name, value in values.items():
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)


def test_loads_valid_settings(clean_env):
    set_env(clean_env)

    settings = load_database_settings()

    assert settings == DatabaseSettings(
        host="localhost",
        port=5432,
        name="financetracker",
        user="financeadmin",
        password="local-test-password",
    )


def test_missing_variables_are_named(clean_env):
    set_env(clean_env, DB_USER=None, DB_PASSWORD=None)

    with pytest.raises(ConfigurationError) as error:
        load_database_settings()

    message = str(error.value)
    assert "DB_USER" in message
    assert "DB_PASSWORD" in message
    assert "DB_PASSWORD_FILE" in message


def test_invalid_port_is_rejected(clean_env):
    set_env(clean_env, DB_PORT="not-a-port")

    with pytest.raises(ConfigurationError, match="DB_PORT must be an integer"):
        load_database_settings()


@pytest.mark.parametrize("port", ["0", "65536", "-1"])
def test_out_of_range_port_is_rejected(clean_env, port):
    set_env(clean_env, DB_PORT=port)

    with pytest.raises(
        ConfigurationError,
        match="DB_PORT must be between 1 and 65535",
    ):
        load_database_settings()


def test_error_message_does_not_include_values(clean_env):
    secret_value = VALID_ENV["DB_PASSWORD"]
    set_env(clean_env, DB_PASSWORD=None, DB_USER=secret_value)

    with pytest.raises(ConfigurationError) as error:
        load_database_settings()

    assert secret_value not in str(error.value)


TEST_ENV = {
    "TEST_DB_HOST": "localhost",
    "TEST_DB_PORT": "5433",
    "TEST_DB_NAME": "financetracker_test",
    "TEST_DB_USER": "test_user",
    "TEST_DB_PASSWORD": "test-password",
}


def set_test_env(monkeypatch, **overrides):
    values = {**TEST_ENV, **overrides}
    for name, value in values.items():
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)


def test_test_db_vars_take_precedence(clean_env):
    set_env(clean_env)
    set_test_env(clean_env)

    settings = load_database_settings()

    assert settings.host == "localhost"
    assert settings.port == 5433
    assert settings.name == "financetracker_test"


def test_test_db_name_must_look_like_a_test_database(clean_env):
    set_env(clean_env)
    set_test_env(clean_env, TEST_DB_NAME="production")

    with pytest.raises(ConfigurationError, match="TEST_DB_NAME must contain 'test'"):
        load_database_settings()


def test_test_db_name_must_not_match_app_db_name(clean_env):
    set_env(clean_env, DB_NAME="financetracker_test")
    set_test_env(clean_env)

    with pytest.raises(ConfigurationError, match="TEST_DB_NAME matches DB_NAME"):
        load_database_settings()


def test_invalid_test_db_port_names_test_var(clean_env):
    set_test_env(clean_env, TEST_DB_PORT="not-a-port")

    with pytest.raises(ConfigurationError, match="TEST_DB_PORT must be an integer"):
        load_database_settings()


def test_loads_password_from_file_stripping_trailing_newlines(clean_env, tmp_path):
    password_file = tmp_path / "db_password"
    password_file.write_text("rotated-secret\r\n", encoding="utf-8")
    set_env(clean_env, DB_PASSWORD=None, DB_PASSWORD_FILE=str(password_file))

    settings = load_database_settings()

    assert settings.password == "rotated-secret"


def test_password_file_preserves_non_newline_whitespace(clean_env, tmp_path):
    password_file = tmp_path / "db_password"
    password_file.write_text("  padded-secret  \n", encoding="utf-8")
    set_env(clean_env, DB_PASSWORD=None, DB_PASSWORD_FILE=str(password_file))

    settings = load_database_settings()

    assert settings.password == "  padded-secret  "


def test_password_file_is_read_on_each_load(clean_env, tmp_path):
    password_file = tmp_path / "db_password"
    password_file.write_text("first-secret\n", encoding="utf-8")
    set_env(clean_env, DB_PASSWORD=None, DB_PASSWORD_FILE=str(password_file))

    assert load_database_settings().password == "first-secret"

    password_file.write_text("second-secret\n", encoding="utf-8")

    assert load_database_settings().password == "second-secret"


def test_setting_both_password_and_password_file_is_rejected(clean_env, tmp_path):
    password_file = tmp_path / "db_password"
    password_file.write_text("file-secret\n", encoding="utf-8")
    set_env(
        clean_env,
        DB_PASSWORD="env-secret",
        DB_PASSWORD_FILE=str(password_file),
    )

    with pytest.raises(ConfigurationError) as error:
        load_database_settings()

    message = str(error.value)
    assert "DB_PASSWORD" in message
    assert "DB_PASSWORD_FILE" in message
    assert "env-secret" not in message
    assert "file-secret" not in message


def test_missing_password_file_is_rejected(clean_env, tmp_path):
    missing_file = tmp_path / "does-not-exist"
    set_env(clean_env, DB_PASSWORD=None, DB_PASSWORD_FILE=str(missing_file))

    with pytest.raises(ConfigurationError, match="DB_PASSWORD_FILE could not be read"):
        load_database_settings()


@pytest.mark.parametrize("content", ["", "\n", "   \r\n"])
def test_empty_password_file_is_rejected(clean_env, tmp_path, content):
    password_file = tmp_path / "db_password"
    password_file.write_text(content, encoding="utf-8")
    set_env(clean_env, DB_PASSWORD=None, DB_PASSWORD_FILE=str(password_file))

    with pytest.raises(ConfigurationError, match="DB_PASSWORD_FILE is empty"):
        load_database_settings()


def test_directory_as_password_file_is_rejected(clean_env, tmp_path):
    set_env(clean_env, DB_PASSWORD=None, DB_PASSWORD_FILE=str(tmp_path))

    with pytest.raises(ConfigurationError, match="DB_PASSWORD_FILE could not be read"):
        load_database_settings()


def test_invalid_utf8_password_file_is_rejected(clean_env, tmp_path):
    password_file = tmp_path / "db_password"
    password_file.write_bytes(b"\xff\xfe\x00")
    set_env(clean_env, DB_PASSWORD=None, DB_PASSWORD_FILE=str(password_file))

    with pytest.raises(ConfigurationError, match="DB_PASSWORD_FILE could not be read"):
        load_database_settings()


def test_test_db_vars_take_precedence_over_password_file(clean_env, tmp_path):
    set_env(
        clean_env,
        DB_PASSWORD=None,
        DB_PASSWORD_FILE=str(tmp_path / "missing-password-file"),
    )
    set_test_env(clean_env)

    settings = load_database_settings()

    assert settings.password == "test-password"

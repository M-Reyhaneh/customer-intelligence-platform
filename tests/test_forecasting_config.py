"""Test configuration without accessing real credentials."""

import os

import pytest

from forecasting_config import REQUIRED_DB_KEYS, load_db_config

SETTINGS = {
    "DB_HOST": "localhost",
    "DB_PORT": "5432",
    "DB_NAME": "test_db",
    "DB_USER": "test_user",
    "DB_PASSWORD": "synthetic-secret",
}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in REQUIRED_DB_KEYS:
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def env_file(tmp_path):
    path = tmp_path / ".env"
    path.write_text(
        "".join(f"{key}={value}\n" for key, value in SETTINGS.items()),
        encoding="utf-8",
    )
    return path


def test_file_config_and_no_environment_mutation(env_file):
    config = load_db_config(env_file)
    assert (config.host, config.port, config.dbname, config.user) == (
        "localhost", 5432, "test_db", "test_user"
    )
    assert config.password == SETTINGS["DB_PASSWORD"]
    assert SETTINGS["DB_PASSWORD"] not in repr(config)
    assert all(key not in os.environ for key in REQUIRED_DB_KEYS)


def test_environment_only(monkeypatch):
    for key, value in SETTINGS.items():
        monkeypatch.setenv(key, value)
    assert load_db_config().port == 5432


def test_environment_overrides_file(env_file, monkeypatch):
    monkeypatch.setenv("DB_PORT", "5433")
    monkeypatch.setenv("DB_PASSWORD", "override-secret")
    config = load_db_config(env_file)
    assert config.port == 5433
    assert config.password == "override-secret"
    assert "override-secret" not in repr(config)


def test_literal_password_is_not_interpolated(env_file, monkeypatch):
    monkeypatch.setenv("TOKEN", "expanded")
    env_file.write_text(
        "".join(f"{k}={v}\n" for k, v in (SETTINGS | {"DB_PASSWORD": "${TOKEN}"}).items()),
        encoding="utf-8",
    )
    assert load_db_config(env_file).password == "${TOKEN}"


@pytest.mark.parametrize("key", REQUIRED_DB_KEYS)
def test_missing_setting(monkeypatch, key):
    for name, value in SETTINGS.items():
        if name != key:
            monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=key):
        load_db_config()


@pytest.mark.parametrize("port", ["0", "-1", "65536", "abc", "5432.0"])
def test_invalid_port(env_file, monkeypatch, port):
    monkeypatch.setenv("DB_PORT", port)
    with pytest.raises(ValueError, match="DB_PORT"):
        load_db_config(env_file)


def test_blank_override_is_not_silently_ignored(env_file, monkeypatch):
    monkeypatch.setenv("DB_PASSWORD", " ")
    with pytest.raises(ValueError, match="DB_PASSWORD"):
        load_db_config(env_file)


def test_missing_explicit_file(tmp_path):
    with pytest.raises(ValueError, match="environment file"):
        load_db_config(tmp_path / "missing.env")

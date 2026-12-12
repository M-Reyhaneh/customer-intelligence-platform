"""Verify the CLI boundary without a live database."""

import logging
from datetime import date
from pathlib import Path
from unittest.mock import Mock

import pytest

from forecasting_cli import main
from forecasting_db import DatabaseExtractionError


@pytest.fixture
def batch(monkeypatch):
    runner = Mock()
    monkeypatch.setattr("forecasting_cli.run_batch_forecast", runner)
    return runner


def arguments(tmp_path):
    return [
        "--forecast-week", "2018-08-27",
        "--output-dir", str(tmp_path / "run"),
        "--repo-root", str(tmp_path),
        "--env-file", str(tmp_path / ".env"),
    ]


def test_success_delegates_to_pipeline(tmp_path, batch, caplog):
    with caplog.at_level(logging.INFO):
        assert main(arguments(tmp_path)) == 0
    batch.assert_called_once_with(
        forecast_week=date(2018, 8, 27),
        output_dir=tmp_path / "run",
        repo_root=tmp_path,
        env_file=tmp_path / ".env",
    )
    assert "Run succeeded" in caplog.text
    assert "duration_seconds=" in caplog.text


def test_environment_only_and_default_checkout(tmp_path, batch, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["--forecast-week", "2018-08-27", "--output-dir", "run"]) == 0
    batch.assert_called_once_with(
        forecast_week=date(2018, 8, 27),
        output_dir=Path("run"),
        repo_root=tmp_path,
        env_file=None,
    )


@pytest.mark.parametrize(
    "value", ["2018-08-28", "2018-8-27", "20180827", "invalid", "0001-01-01"]
)
def test_invalid_date_never_calls_pipeline(tmp_path, batch, value):
    argv = arguments(tmp_path)
    argv[1] = value
    with pytest.raises(SystemExit) as error:
        main(argv)
    assert error.value.code == 2
    batch.assert_not_called()


def test_missing_required_argument(batch):
    with pytest.raises(SystemExit) as error:
        main(["--forecast-week", "2018-08-27"])
    assert error.value.code == 2
    batch.assert_not_called()


def test_help_does_not_run_pipeline(batch, capsys):
    with pytest.raises(SystemExit) as error:
        main(["--help"])
    assert error.value.code == 0
    assert "--forecast-week" in capsys.readouterr().out
    batch.assert_not_called()


@pytest.mark.parametrize(
    ("error_type", "message"),
    [
        (FileExistsError, "already exists"),
        (DatabaseExtractionError, "Database extraction failed"),
        (ValueError, "Invalid configuration"),
        (OSError, "Filesystem operation failed"),
        (RuntimeError, "Unexpected batch failure"),
    ],
)
def test_runtime_failures_have_safe_nonzero_status(tmp_path, batch, caplog, error_type, message):
    batch.side_effect = error_type("synthetic-secret")
    assert main(arguments(tmp_path)) == 1
    assert message in caplog.text
    assert "synthetic-secret" not in caplog.text
    assert "Run succeeded" not in caplog.text


def test_interruption_is_not_success(tmp_path, batch, caplog):
    batch.side_effect = KeyboardInterrupt
    assert main(arguments(tmp_path)) == 130
    assert "Run interrupted" in caplog.text
    assert "Run succeeded" not in caplog.text

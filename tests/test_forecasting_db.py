"""Check extraction orchestration without a running database."""

from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, call

import psycopg
import pytest

from forecasting_batch_data import validate_source_week
from forecasting_config import DatabaseConfig
from forecasting_db import (
    COVERAGE_SQL,
    TOTAL_SQL,
    DatabaseExtractionError,
    extract_source_week,
)
from forecasting_final import SELECTED_CATEGORIES
from forecasting_predictor import predict_next_week

SOURCE = date(2018, 8, 20)
TARGET = date(2018, 8, 27)
DAYS = tuple(SOURCE + timedelta(days=i) for i in range(7))
SQL_PATH = Path(__file__).resolve().parents[1] / "sql" / "27_forecasting_weekly_items.sql"


@pytest.fixture
def config():
    return DatabaseConfig("localhost", 5432, "test_db", "test_user", "synthetic-secret")


@pytest.fixture
def fake_db(monkeypatch):
    connect = MagicMock()
    conn = connect.return_value.__enter__.return_value
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.description = [SimpleNamespace(name=name) for name in (
        "week_start", "category", "item_count"
    )]
    cursor.fetchone.side_effect = [(TARGET,), (40,)]
    cursor.fetchall.side_effect = [
        [(SOURCE, SELECTED_CATEGORIES[0], 12), (SOURCE, "other", 28)],
        [(day,) for day in DAYS],
    ]
    monkeypatch.setattr("forecasting_db.psycopg.connect", connect)
    return connect, conn, cursor


def test_extracts_exact_interval_in_one_read_only_snapshot(config, fake_db):
    connect, conn, cursor = fake_db

    def check_transaction(*args, **kwargs):
        assert conn.read_only is True
        assert conn.isolation_level == psycopg.IsolationLevel.REPEATABLE_READ

    cursor.execute.side_effect = check_transaction
    result = extract_source_week(config, forecast_week=TARGET, weekly_sql_path=SQL_PATH)

    connect.assert_called_once_with(
        host=config.host, port=config.port, dbname=config.dbname, user=config.user,
        password=config.password, connect_timeout=10, autocommit=False,
    )
    conn.cursor.assert_called_once_with()
    assert cursor.execute.call_args_list == [
        call("SELECT CURRENT_DATE;"),
        call(SQL_PATH.read_text(encoding="utf-8"), (SOURCE, TARGET)),
        call(COVERAGE_SQL, (SOURCE, TARGET)),
        call(TOTAL_SQL, (SOURCE, TARGET)),
    ]
    conn.cursor.return_value.__exit__.assert_called_once_with(None, None, None)
    connect.return_value.__exit__.assert_called_once_with(None, None, None)
    assert result.source_week == SOURCE
    assert result.forecast_week == TARGET
    assert result.coverage_dates == DAYS
    assert result.expected_total == 40

    counts = validate_source_week(
        result.weekly, source_week=result.source_week,
        coverage_dates=result.coverage_dates, expected_total=result.expected_total,
    )
    forecast = predict_next_week(counts, source_week=SOURCE, forecast_week=TARGET)
    assert forecast["prediction"].tolist() == [12] + [0] * 9


@pytest.mark.parametrize("target", ["2018-08-27", date(2018, 8, 28)])
def test_rejects_invalid_request_before_connection(config, fake_db, target):
    connect, _, _ = fake_db
    with pytest.raises(ValueError, match="Monday"):
        extract_source_week(config, forecast_week=target, weekly_sql_path=SQL_PATH)
    connect.assert_not_called()


def test_rejects_unelapsed_week(config, fake_db):
    _, _, cursor = fake_db
    cursor.fetchone.side_effect = [(SOURCE,)]
    with pytest.raises(ValueError, match="not elapsed"):
        extract_source_week(config, forecast_week=TARGET, weekly_sql_path=SQL_PATH)
    cursor.execute.assert_called_once_with("SELECT CURRENT_DATE;")


@pytest.mark.parametrize("kind", ["missing", "empty"])
def test_rejects_invalid_sql_file_before_connection(config, fake_db, tmp_path, kind):
    connect, _, _ = fake_db
    path = tmp_path / "query.sql"
    if kind == "empty":
        path.write_text(" ", encoding="utf-8")
    with pytest.raises(ValueError, match="SQL file"):
        extract_source_week(config, forecast_week=TARGET, weekly_sql_path=path)
    connect.assert_not_called()


def test_connection_error_is_safe(config, fake_db):
    connect, _, _ = fake_db
    connect.side_effect = psycopg.OperationalError(config.password)
    with pytest.raises(DatabaseExtractionError, match="connection") as error:
        extract_source_week(config, forecast_week=TARGET, weekly_sql_path=SQL_PATH)
    assert config.password not in str(error.value)
    assert error.value.__suppress_context__


@pytest.mark.parametrize(
    ("stage", "successful_queries"),
    [("weekly aggregation", 1), ("coverage query", 2), ("reconciliation query", 3)],
)
def test_query_error_closes_connection(config, fake_db, stage, successful_queries):
    connect, _, cursor = fake_db
    cursor.execute.side_effect = [None] * successful_queries + [
        psycopg.OperationalError(config.password)
    ]
    with pytest.raises(DatabaseExtractionError, match=stage) as error:
        extract_source_week(config, forecast_week=TARGET, weekly_sql_path=SQL_PATH)
    assert config.password not in str(error.value)
    connect.return_value.__exit__.assert_called_once()
    assert connect.return_value.__exit__.call_args.args[0] is psycopg.OperationalError


def test_incomplete_data_is_rejected_by_validator(config, fake_db):
    _, _, cursor = fake_db
    cursor.fetchall.side_effect = [
        [(SOURCE, SELECTED_CATEGORIES[0], 12)],
        [(day,) for day in DAYS[:-1]],
    ]
    result = extract_source_week(config, forecast_week=TARGET, weekly_sql_path=SQL_PATH)
    with pytest.raises(ValueError, match="coverage"):
        validate_source_week(
            result.weekly, source_week=result.source_week,
            coverage_dates=result.coverage_dates, expected_total=result.expected_total,
        )

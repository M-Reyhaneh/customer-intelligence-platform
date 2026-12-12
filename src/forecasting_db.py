"""Extract one source week and its quality evidence from PostgreSQL."""

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import psycopg

from forecasting_config import DatabaseConfig

logger = logging.getLogger(__name__)

COVERAGE_SQL = """
SELECT DISTINCT order_purchase_date
FROM analytics.fact_orders
WHERE order_purchase_date >= %s AND order_purchase_date < %s
ORDER BY order_purchase_date;
"""

TOTAL_SQL = """
SELECT COUNT(*)
FROM analytics.fact_order_items
WHERE order_purchase_date >= %s AND order_purchase_date < %s;
"""


class DatabaseExtractionError(RuntimeError):
    """A safe error at the database extraction boundary."""


@dataclass(frozen=True)
class SourceWeekExtract:
    """Observed data and evidence, not yet validated by the data-quality layer."""

    source_week: date
    forecast_week: date
    weekly: pd.DataFrame
    coverage_dates: tuple[date, ...]
    expected_total: int


def extract_source_week(
    config: DatabaseConfig, *, forecast_week: date, weekly_sql_path: Path
) -> SourceWeekExtract:
    """Read the prior week and quality evidence in one consistent snapshot.

    The SQL path must point to the trusted project aggregation query.
    The database session calendar determines whether the week has elapsed.
    This historical replay does not reconstruct past ingestion timestamps.
    """
    if type(forecast_week) is not date or forecast_week.weekday() != 0:
        raise ValueError("Forecast week must be a Monday calendar date.")

    try:
        source_week = forecast_week - timedelta(days=7)
    except OverflowError:
        raise ValueError("Forecast week is outside the supported date range.") from None

    try:
        weekly_sql = weekly_sql_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        raise ValueError("Unable to read the weekly aggregation SQL file.") from None
    if not weekly_sql.strip():
        raise ValueError("Weekly aggregation SQL file is empty.")

    params = (source_week, forecast_week)
    stage = "connection"
    try:
        with psycopg.connect(
            host=config.host,
            port=config.port,
            dbname=config.dbname,
            user=config.user,
            password=config.password,
            connect_timeout=10,
            autocommit=False,
        ) as conn:
            stage = "transaction"
            conn.read_only = True
            conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            with conn.cursor() as cursor:
                stage = "calendar check"
                cursor.execute("SELECT CURRENT_DATE;")
                current = cursor.fetchone()
                if current is None:
                    raise DatabaseExtractionError("Database calendar check returned no row.")
                if forecast_week > current[0]:
                    raise ValueError("Source week has not elapsed.")

                stage = "weekly aggregation"
                cursor.execute(weekly_sql, params)
                columns = [column.name for column in cursor.description]
                weekly = pd.DataFrame(cursor.fetchall(), columns=columns)

                stage = "coverage query"
                cursor.execute(COVERAGE_SQL, params)
                coverage_dates = tuple(row[0] for row in cursor.fetchall())

                stage = "reconciliation query"
                cursor.execute(TOTAL_SQL, params)
                total = cursor.fetchone()
                if total is None:
                    raise DatabaseExtractionError("Reconciliation query returned no row.")
            stage = "transaction completion"
    except psycopg.Error:
        # Driver diagnostics may contain connection details; keep this boundary safe.
        logger.error("database_failure stage=%s", stage)
        raise DatabaseExtractionError(f"Database extraction failed at {stage}.") from None

    return SourceWeekExtract(
        source_week=source_week,
        forecast_week=forecast_week,
        weekly=weekly,
        coverage_dates=coverage_dates,
        expected_total=total[0],
    )

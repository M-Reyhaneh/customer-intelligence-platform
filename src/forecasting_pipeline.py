"""Orchestrate a reliable one-week batch forecast."""

import logging
from datetime import date
from pathlib import Path

from forecasting_artifacts import (
    build_run_metadata,
    csv_bytes,
    ensure_new_run_directory,
    publish_artifacts,
    validate_forecast_output,
)
from forecasting_batch_data import validate_source_week
from forecasting_config import load_db_config
from forecasting_db import extract_source_week
from forecasting_predictor import predict_next_week

logger = logging.getLogger(__name__)


def run_batch_forecast(
    *,
    forecast_week: date,
    output_dir: Path,
    repo_root: Path,
    env_file: Path | None = None,
) -> Path:
    """Generate and publish a validated run, returning its directory.

    The repository root supplies the trusted SQL and checkout provenance.
    The environment file is optional; process settings can also be used.
    """
    logger.info("stage=preflight forecast_week=%s", forecast_week)
    ensure_new_run_directory(output_dir)
    logger.info("stage=configuration")
    config = load_db_config(env_file)
    logger.info("stage=extraction forecast_week=%s", forecast_week)
    extracted = extract_source_week(
        config,
        forecast_week=forecast_week,
        weekly_sql_path=repo_root / "sql" / "27_forecasting_weekly_items.sql",
    )
    if extracted.forecast_week != forecast_week:
        raise ValueError("Extracted forecast week does not match the request.")

    logger.info("stage=validation source_week=%s", extracted.source_week)
    counts = validate_source_week(
        extracted.weekly,
        source_week=extracted.source_week,
        coverage_dates=extracted.coverage_dates,
        expected_total=extracted.expected_total,
    )
    logger.info(
        "source_validated sparse_rows=%d coverage_days=%d reconciled_items=%d",
        len(extracted.weekly), len(set(extracted.coverage_dates)), extracted.expected_total,
    )
    logger.info("stage=prediction")
    forecast = predict_next_week(
        counts,
        source_week=extracted.source_week,
        forecast_week=forecast_week,
    )
    logger.info("stage=output_validation")
    validate_forecast_output(
        forecast, source_week=extracted.source_week, forecast_week=forecast_week
    )
    logger.info("output_validated forecast_rows=%d", len(forecast))
    logger.info("stage=metadata")
    forecast_csv = csv_bytes(forecast)
    metadata = build_run_metadata(extracted, forecast, forecast_csv, repo_root=repo_root)
    logger.info("stage=publication")
    published = publish_artifacts(output_dir, forecast_csv=forecast_csv, metadata=metadata)
    logger.info("publication_complete forecast_week=%s", forecast_week)
    return published

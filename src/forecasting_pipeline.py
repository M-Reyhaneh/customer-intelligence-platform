"""Orchestrate a reliable one-week batch forecast."""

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
    ensure_new_run_directory(output_dir)
    config = load_db_config(env_file)
    extracted = extract_source_week(
        config,
        forecast_week=forecast_week,
        weekly_sql_path=repo_root / "sql" / "27_forecasting_weekly_items.sql",
    )
    if extracted.forecast_week != forecast_week:
        raise ValueError("Extracted forecast week does not match the request.")

    counts = validate_source_week(
        extracted.weekly,
        source_week=extracted.source_week,
        coverage_dates=extracted.coverage_dates,
        expected_total=extracted.expected_total,
    )
    forecast = predict_next_week(
        counts,
        source_week=extracted.source_week,
        forecast_week=forecast_week,
    )
    validate_forecast_output(
        forecast, source_week=extracted.source_week, forecast_week=forecast_week
    )
    forecast_csv = csv_bytes(forecast)
    metadata = build_run_metadata(extracted, forecast, forecast_csv, repo_root=repo_root)
    return publish_artifacts(output_dir, forecast_csv=forecast_csv, metadata=metadata)

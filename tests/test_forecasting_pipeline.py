"""Exercise batch orchestration with a synthetic database boundary."""

import hashlib
import json
import logging
from datetime import date, timedelta
from unittest.mock import Mock

import pandas as pd
import pytest

from forecasting_config import DatabaseConfig
from forecasting_db import SourceWeekExtract
from forecasting_final import SELECTED_CATEGORIES
from forecasting_pipeline import run_batch_forecast

SOURCE = date(2018, 8, 20)
TARGET = date(2018, 8, 27)


@pytest.fixture
def source():
    return SourceWeekExtract(
        source_week=SOURCE,
        forecast_week=TARGET,
        weekly=pd.DataFrame({
            "week_start": [SOURCE, SOURCE],
            "category": [SELECTED_CATEGORIES[0], "other"],
            "item_count": [12, 28],
        }),
        coverage_dates=tuple(SOURCE + timedelta(days=i) for i in range(7)),
        expected_total=40,
    )


@pytest.fixture
def boundary(monkeypatch, source):
    config = DatabaseConfig("localhost", 5432, "test_db", "test_user", "synthetic-secret")
    loader = Mock(return_value=config)
    extractor = Mock(return_value=source)
    monkeypatch.setattr("forecasting_pipeline.load_db_config", loader)
    monkeypatch.setattr("forecasting_pipeline.extract_source_week", extractor)
    monkeypatch.setattr(
        "forecasting_artifacts.git_provenance", lambda _: ("synthetic-revision", False)
    )
    return loader, extractor, config


def run(tmp_path, name="run"):
    return run_batch_forecast(
        forecast_week=TARGET,
        output_dir=tmp_path / name,
        repo_root=tmp_path,
        env_file=tmp_path / ".env",
    )


def metadata(path):
    return json.loads((path / "run_metadata.json").read_text(encoding="utf-8"))


def test_batch_metadata_and_repeatable_forecast(tmp_path, boundary):
    loader, extractor, config = boundary
    first = run(tmp_path)
    loader.assert_called_once_with(tmp_path / ".env")
    extractor.assert_called_once_with(
        config, forecast_week=TARGET,
        weekly_sql_path=tmp_path / "sql" / "27_forecasting_weekly_items.sql",
    )
    payload = (first / "forecast.csv").read_bytes()
    result = pd.read_csv(first / "forecast.csv")
    assert result["category"].tolist() == list(SELECTED_CATEGORIES)
    assert result["prediction"].tolist() == [12] + [0] * 9
    meta = metadata(first)
    assert meta["contract_version"] == 1
    assert meta["model"] == "naive"
    assert meta["code_revision"] == "synthetic-revision"
    assert meta["dirty_tree"] is False
    assert meta["source_week"] == SOURCE.isoformat()
    assert meta["forecast_week"] == TARGET.isoformat()
    assert meta["reconciled_item_count"] == 40
    assert len(meta["coverage_dates"]) == 7
    assert meta["forecast_rows"] == 10
    assert meta["forecast_sha256"] == hashlib.sha256(payload).hexdigest()
    assert len(meta["input_sha256"]) == 64
    assert meta["run_timestamp_utc"].endswith("+00:00")
    assert "synthetic-secret" not in json.dumps(meta)

    second = run(tmp_path, "rerun")
    assert (second / "forecast.csv").read_bytes() == payload
    assert metadata(second)["input_sha256"] == meta["input_sha256"]
    assert metadata(second)["forecast_sha256"] == meta["forecast_sha256"]


def test_existing_run_rejected_before_extraction(tmp_path, boundary):
    loader, extractor, _ = boundary
    (tmp_path / "run").mkdir()
    with pytest.raises(FileExistsError, match="already exists"):
        run(tmp_path)
    loader.assert_not_called()
    extractor.assert_not_called()


def test_failed_reconciliation_never_predicts_or_publishes(tmp_path, boundary, source, monkeypatch):
    source.weekly.loc[0, "item_count"] = 13
    predictor = Mock()
    monkeypatch.setattr("forecasting_pipeline.predict_next_week", predictor)
    with pytest.raises(ValueError, match="reconciliation"):
        run(tmp_path)
    predictor.assert_not_called()
    assert not (tmp_path / "run").exists()


def test_extraction_failure_never_publishes(tmp_path, boundary):
    _, extractor, _ = boundary
    extractor.side_effect = RuntimeError("synthetic extraction failure")
    with pytest.raises(RuntimeError, match="synthetic extraction"):
        run(tmp_path)
    assert not (tmp_path / "run").exists()


def test_invalid_model_output_never_publishes(tmp_path, boundary, monkeypatch):
    monkeypatch.setattr("forecasting_pipeline.predict_next_week", Mock(return_value=pd.DataFrame()))
    with pytest.raises(ValueError, match="Invalid forecast"):
        run(tmp_path)
    assert not (tmp_path / "run").exists()

def test_stage_logs_and_no_credentials(tmp_path, boundary, caplog):
    with caplog.at_level(logging.INFO, logger="forecasting_pipeline"):
        run(tmp_path)
    stages = [
        record.getMessage().split()[0]
        for record in caplog.records
        if record.name == "forecasting_pipeline"
        and record.getMessage().startswith("stage=")
    ]
    assert stages == [
        "stage=preflight", "stage=configuration", "stage=extraction",
        "stage=validation", "stage=prediction", "stage=output_validation",
        "stage=metadata", "stage=publication",
    ]
    assert "reconciled_items=40" in caplog.text
    assert "forecast_rows=10" in caplog.text
    assert "publication_complete" in caplog.text
    assert "synthetic-secret" not in caplog.text

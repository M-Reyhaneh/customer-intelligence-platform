"""Artifact contract and local publication tests."""

import hashlib
import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from forecasting_artifacts import (
    csv_bytes,
    git_provenance,
    input_sha256,
    publish_artifacts,
    validate_forecast_output,
)
from forecasting_final import SELECTED_CATEGORIES
from forecasting_predictor import predict_next_week

SOURCE = date(2018, 8, 20)
TARGET = date(2018, 8, 27)


@pytest.fixture
def forecast():
    return predict_next_week(
        pd.Series(range(10), index=list(SELECTED_CATEGORIES)),
        source_week=SOURCE, forecast_week=TARGET,
    )


def validate(frame):
    validate_forecast_output(frame, source_week=SOURCE, forecast_week=TARGET)


def test_valid_output_and_canonical_bytes(forecast):
    validate(forecast)
    payload = csv_bytes(forecast)
    assert payload.startswith(b"forecast_week,source_week,category,prediction,model\n")
    assert b"\r" not in payload
    assert len(payload.splitlines()) == 11


@pytest.mark.parametrize("kind", ["missing_row", "extra_column", "wrong_order", "duplicate"])
def test_invalid_output_shape_or_categories(forecast, kind):
    if kind == "missing_row":
        forecast = forecast.iloc[:-1]
    elif kind == "extra_column":
        forecast["actual"] = 1
    elif kind == "wrong_order":
        forecast = forecast.iloc[::-1]
    else:
        forecast.loc[1, "category"] = forecast.loc[0, "category"]
    with pytest.raises(ValueError, match="Invalid forecast"):
        validate(forecast)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("model", "other"),
        ("source_week", "2018-08-13"),
        ("forecast_week", "2018-09-03"),
        ("prediction", -1),
        ("prediction", 1.5),
        ("prediction", True),
        ("prediction", pd.NA),
    ],
)
def test_invalid_output_values(forecast, field, value):
    forecast[field] = forecast[field].astype(object)
    forecast.loc[0, field] = value
    with pytest.raises(ValueError, match="Invalid forecast|nonnegative integers"):
        validate(forecast)


def test_input_hash_ignores_row_order_but_not_unselected_data():
    weekly = pd.DataFrame({
        "week_start": [SOURCE, SOURCE],
        "category": [SELECTED_CATEGORIES[0], "other"],
        "item_count": [12, 28],
    })
    first = input_sha256(weekly)
    assert first == input_sha256(weekly.iloc[::-1])
    changed = weekly.copy()
    changed.loc[1, "item_count"] = 29
    assert first != input_sha256(changed)


def test_git_unavailable_is_explicitly_unknown(monkeypatch, tmp_path):
    monkeypatch.setattr("forecasting_artifacts.shutil.which", lambda _: None)
    assert git_provenance(tmp_path) == ("unknown", None)


def test_publish_exact_bytes_and_reject_existing_run(tmp_path, forecast):
    dest = tmp_path / "runs" / "first"
    payload = csv_bytes(forecast)
    meta = {"forecast_sha256": hashlib.sha256(payload).hexdigest()}
    assert publish_artifacts(dest, forecast_csv=payload, metadata=meta) == dest
    assert (dest / "forecast.csv").read_bytes() == payload
    assert json.loads((dest / "run_metadata.json").read_text(encoding="utf-8")) == meta
    with pytest.raises(FileExistsError, match="already exists"):
        publish_artifacts(dest, forecast_csv=b"changed", metadata={})
    assert (dest / "forecast.csv").read_bytes() == payload
    assert list(dest.parent.iterdir()) == [dest]


@pytest.mark.parametrize("failure", ["metadata_write", "rename"])
def test_publication_failure_cleans_staging(monkeypatch, tmp_path, failure):
    dest = tmp_path / "run"
    if failure == "metadata_write":
        original = Path.write_bytes

        def fail_write(path, data):
            if path.name == "run_metadata.json":
                raise OSError("synthetic write failure")
            return original(path, data)

        monkeypatch.setattr(Path, "write_bytes", fail_write)
    else:
        def fail_rename(*args, **kwargs):
            raise OSError("synthetic rename failure")

        monkeypatch.setattr(Path, "rename", fail_rename)

    with pytest.raises(OSError, match="synthetic"):
        publish_artifacts(dest, forecast_csv=b"forecast", metadata={})
    assert not dest.exists()
    assert list(tmp_path.iterdir()) == []

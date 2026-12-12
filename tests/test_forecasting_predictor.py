"""Verify the standalone predictor with synthetic data only."""

from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal, assert_series_equal

from forecasting_baselines import DEVELOPMENT_WEEKS, VALIDATION_WEEKS
from forecasting_final import SELECTED_CATEGORIES, evaluate_naive
from forecasting_predictor import FORECAST_COLUMNS, predict_next_week

SOURCE = date(2018, 8, 20)
TARGET = date(2018, 8, 27)


@pytest.fixture
def counts():
    return pd.Series(range(10), index=list(SELECTED_CATEGORIES), dtype="int64")


def predict(counts, source=SOURCE, target=TARGET):
    return predict_next_week(counts, source_week=source, forecast_week=target)


def test_exact_output_contract(counts):
    result = predict(counts.iloc[::-1])
    expected = pd.DataFrame({
        "forecast_week": "2018-08-27",
        "source_week": "2018-08-20",
        "category": list(SELECTED_CATEGORIES),
        "prediction": list(range(10)),
        "model": "naive",
    })
    assert_frame_equal(result, expected)
    assert tuple(result.columns) == FORECAST_COLUMNS
    assert not result.duplicated(["forecast_week", "category"]).any()


def test_deterministic_and_does_not_mutate_input(counts):
    original = counts.copy(deep=True)
    first = predict(counts)
    second = predict(counts)
    assert_frame_equal(first, second)
    first.loc[0, "prediction"] = 999
    assert_series_equal(counts, original)
    assert_frame_equal(predict(counts), second)


def test_accepts_numpy_integer(counts):
    values = counts.astype(object)
    values.iloc[0] = np.int64(123)
    assert predict(values).iloc[0]["prediction"] == 123


@pytest.mark.parametrize("kind", ["missing", "extra", "duplicate"])
def test_rejects_invalid_category_scope(counts, kind):
    if kind == "missing":
        values = counts.iloc[:-1]
    elif kind == "extra":
        values = pd.concat([counts, pd.Series([5], index=["extra"])])
    else:
        values = pd.concat([counts, counts.iloc[:1]])
    with pytest.raises(ValueError, match="category scope|Duplicate categories"):
        predict(values)


@pytest.mark.parametrize(
    "value", [-1, 1.5, 1.0, "1", True, np.bool_(True), np.nan, np.inf, pd.NA, None]
)
def test_rejects_invalid_count(counts, value):
    values = counts.astype(object)
    values.iloc[0] = value
    with pytest.raises(ValueError, match="nonnegative integer"):
        predict(values)


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (date(2018, 8, 21), TARGET),
        (SOURCE, date(2018, 8, 28)),
        (date(2018, 8, 13), TARGET),
        (TARGET, TARGET),
        (TARGET, SOURCE),
        ("2018-08-20", TARGET),
        (SOURCE, datetime(2018, 8, 27, tzinfo=UTC)),
    ],
)
def test_rejects_invalid_week_boundary(counts, source, target):
    with pytest.raises(ValueError, match="calendar dates|Monday-start"):
        predict(counts, source, target)


def test_rejects_wrong_input_container(counts):
    with pytest.raises(TypeError, match="pandas Series"):
        predict(counts.to_dict())


def test_no_fixed_historical_calendar(counts):
    result = predict(counts, date(2025, 1, 6), date(2025, 1, 13))
    assert result["forecast_week"].eq("2025-01-13").all()
    assert result["prediction"].tolist() == list(range(10))


def test_matches_frozen_evaluator_on_synthetic_validation_history():
    history = pd.DataFrame(
        {category: np.arange(len(DEVELOPMENT_WEEKS)) + i
         for i, category in enumerate(SELECTED_CATEGORIES)},
        index=DEVELOPMENT_WEEKS,
    )
    origin = VALIDATION_WEEKS[0]
    source = origin - pd.Timedelta(days=7)
    forecast = predict(history.loc[source], source.date(), origin.date())
    reference = evaluate_naive(history, "validation")
    reference = reference.loc[reference["week_start"] == origin]
    assert forecast["category"].tolist() == reference["category"].tolist()
    assert forecast["prediction"].tolist() == reference["prediction"].tolist()

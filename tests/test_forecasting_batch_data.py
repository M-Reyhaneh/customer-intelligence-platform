"""Test historical coverage and reconciliation with synthetic records."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from forecasting_batch_data import SOURCE_COLUMNS, validate_source_week
from forecasting_final import SELECTED_CATEGORIES
from forecasting_predictor import predict_next_week

SOURCE = date(2018, 8, 20)
DAYS = [SOURCE + timedelta(days=i) for i in range(7)]


@pytest.fixture
def weekly():
    return pd.DataFrame([
        (SOURCE, SELECTED_CATEGORIES[0], 12),
        (SOURCE, SELECTED_CATEGORIES[2], 7),
        (SOURCE, "unselected", 21),
    ], columns=SOURCE_COLUMNS)


def validate(weekly, **kwargs):
    options = {
        "source_week": SOURCE,
        "coverage_dates": DAYS,
        "expected_total": 40,
    }
    return validate_source_week(weekly, **(options | kwargs))


def test_verified_sparse_data_becomes_dense_without_mutation(weekly):
    before = weekly.copy(deep=True)
    result = validate(weekly.iloc[::-1])
    assert result.index.tolist() == list(SELECTED_CATEGORIES)
    assert result.tolist() == [12, 0, 7, 0, 0, 0, 0, 0, 0, 0]
    pd.testing.assert_frame_equal(weekly, before)
    forecast = predict_next_week(
        result, source_week=SOURCE, forecast_week=SOURCE + timedelta(days=7)
    )
    assert forecast["prediction"].tolist() == result.tolist()


def test_reconciliation_includes_unselected_categories(weekly):
    with pytest.raises(ValueError, match="reconciliation"):
        validate(weekly, expected_total=19)


def test_rejects_missing_day_before_zero_fill(weekly):
    with pytest.raises(ValueError, match="coverage"):
        validate(weekly, coverage_dates=DAYS[:-1])


def test_rejects_out_of_window_coverage(weekly):
    with pytest.raises(ValueError, match="coverage"):
        validate(weekly, coverage_dates=DAYS + [SOURCE + timedelta(days=7)])


def test_rejects_duplicate_category(weekly):
    with pytest.raises(ValueError, match="Duplicate"):
        validate(pd.concat([weekly, weekly.iloc[:1]]))


@pytest.mark.parametrize("week", [date(2018, 8, 27), date(2018, 8, 13), "2018-08-20", None])
def test_rejects_wrong_source_row_date(weekly, week):
    weekly.loc[0, "week_start"] = week
    with pytest.raises(ValueError, match="source week"):
        validate(weekly)


@pytest.mark.parametrize("count", [0, -1, 1.5, 1.0, "12", True, np.bool_(True), np.nan, np.inf, pd.NA])
def test_rejects_invalid_sparse_count(weekly, count):
    weekly["item_count"] = weekly["item_count"].astype(object)
    weekly.loc[0, "item_count"] = count
    with pytest.raises(ValueError, match="positive integers"):
        validate(weekly)


@pytest.mark.parametrize("category", ["", " ", None, 123])
def test_rejects_invalid_category(weekly, category):
    weekly["category"] = weekly["category"].astype(object)
    weekly.loc[0, "category"] = category
    with pytest.raises(ValueError, match="nonempty string"):
        validate(weekly)


def test_rejects_missing_column(weekly):
    with pytest.raises(ValueError, match="required"):
        validate(weekly.drop(columns="category"))


def test_rejects_empty_extract(weekly):
    with pytest.raises(ValueError, match="nonempty"):
        validate(weekly.iloc[:0], expected_total=0)


def test_rejects_non_monday_request(weekly):
    with pytest.raises(ValueError, match="Monday"):
        validate(weekly, source_week=SOURCE + timedelta(days=1))


@pytest.mark.parametrize("total", [-1, 40.0, True, None])
def test_rejects_invalid_expected_total(weekly, total):
    with pytest.raises(ValueError, match="nonnegative integer"):
        validate(weekly, expected_total=total)

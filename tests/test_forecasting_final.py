"""Verify the frozen holdout protocol without accessing Olist."""

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from forecasting_baselines import DEVELOPMENT_WEEKS, walk_forward_baselines
from forecasting_data import WEEKS
from forecasting_final import SELECTED_CATEGORIES, TEST_WEEKS, evaluate_naive


def history():
    return pd.DataFrame(
        {c: np.arange(1, 82) * (i + 1) for i, c in enumerate(SELECTED_CATEGORIES)},
        index=WEEKS,
    )


def test_test_coverage_and_first_origin():
    result = evaluate_naive(history(), "test")
    assert len(result) == 160
    assert not result.duplicated(["week_start", "category"]).any()
    first = result.loc[result["week_start"] == TEST_WEEKS[0]]
    assert first["history_weeks"].eq(65).all()
    assert first.iloc[0]["prediction"] == 65
    assert first.iloc[0]["actual"] == 66
    assert result["history_weeks"].max() == 80


def test_validation_matches_existing_reference():
    data = history().loc[DEVELOPMENT_WEEKS]
    expected = walk_forward_baselines(data).query("model == 'naive'")
    actual = evaluate_naive(data, "validation")
    cols = list(expected.columns)
    keys = ["week_start", "category"]
    assert_frame_equal(
        expected[cols].sort_values(keys).reset_index(drop=True),
        actual[cols].sort_values(keys).reset_index(drop=True),
    )


def test_future_mutation_does_not_change_current_forecast_or_scale():
    original = history()
    changed = original.copy()
    origin = TEST_WEEKS[3]
    changed.loc[origin:, :] += 10000
    before = evaluate_naive(original, "test")
    after = evaluate_naive(changed, "test")
    cols = ["week_start", "category", "prediction", "mase_scale"]
    assert_frame_equal(
        before.loc[before["week_start"] <= origin, cols],
        after.loc[after["week_start"] <= origin, cols],
    )
    assert after.loc[after["week_start"] == TEST_WEEKS[4], "prediction"].iloc[0] == (
        changed.loc[origin, SELECTED_CATEGORIES[0]]
    )


def test_reject_wrong_calendar_scope_and_split():
    with pytest.raises(ValueError, match="calendar"):
        evaluate_naive(history().iloc[:-1], "test")
    with pytest.raises(ValueError, match="calendar"):
        evaluate_naive(history(), "validation")
    with pytest.raises(ValueError, match="scope"):
        evaluate_naive(history().iloc[:, :-1], "test")
    with pytest.raises(ValueError, match="validation or test"):
        evaluate_naive(history(), "train")


def test_reject_invalid_counts():
    data = history()
    data.iloc[0, 0] = -1
    with pytest.raises(ValueError, match="nonnegative"):
        evaluate_naive(data, "test")

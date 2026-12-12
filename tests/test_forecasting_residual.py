"""Verify signed residual learning, clipping and temporal isolation."""

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from forecasting_baselines import (
    DEVELOPMENT_WEEKS,
    VALIDATION_WEEKS,
    walk_forward_baselines,
)
from forecasting_data import TRAIN_END
from forecasting_ml import (
    FEATURES,
    RESIDUAL_MODEL,
    predict_residual_ridge,
    supervised_history,
    walk_forward_residual,
)


def history():
    return pd.DataFrame(
        {"A": np.arange(1, 66), "B": np.arange(1, 66) * 2},
        index=DEVELOPMENT_WEEKS,
    )


def test_constant_series_recovers_naive():
    data = pd.DataFrame({"A": 7, "B": 15}, index=DEVELOPMENT_WEEKS)
    result = walk_forward_residual(data)
    np.testing.assert_allclose(result["correction"], 0)
    np.testing.assert_allclose(result["prediction"], result["naive_prediction"])


def test_signed_linear_change_is_learned():
    for slope in (2, -2):
        data = pd.DataFrame({"A": 200 + slope * np.arange(65)}, index=DEVELOPMENT_WEEKS)
        result = walk_forward_residual(data)
        np.testing.assert_allclose(result["correction"], slope)
        np.testing.assert_allclose(result["prediction"], result["actual"])


def test_clipping_only_after_signed_correction():
    rows = supervised_history(history())
    train = rows.loc[rows["week_start"] < TRAIN_END].copy()
    train["actual"] = train["lag_1"] - 1
    current = rows.loc[rows["week_start"] == TRAIN_END, list(FEATURES)].copy()
    current["lag_1"] = 0.25
    correction, prediction = predict_residual_ridge(train, current)
    np.testing.assert_allclose(correction, -1)
    np.testing.assert_allclose(prediction, 0)


def test_current_target_not_needed_or_used():
    rows = supervised_history(history())
    train = rows.loc[rows["week_start"] < TRAIN_END]
    current = rows.loc[rows["week_start"] == TRAIN_END].copy()
    before = predict_residual_ridge(train, current.loc[:, list(FEATURES)])
    current["actual"] = 999999
    after = predict_residual_ridge(train, current)
    for a, b in zip(before, after, strict=True):
        np.testing.assert_allclose(a, b)


def test_shared_naive_reference_and_coverage():
    data = history()
    result = walk_forward_residual(data)
    naive = walk_forward_baselines(data).query("model == 'naive'")
    keys = ["week_start", "category"]
    a = result.set_index(keys).sort_index()
    b = naive.set_index(keys).sort_index()
    assert len(a) == 32
    assert a.index.is_unique
    assert set(result["model"]) == {RESIDUAL_MODEL}
    assert result["train_rows"].min() == 82
    assert result["train_rows"].max() == 112
    assert_frame_equal(
        a[["actual", "mase_scale", "history_weeks"]],
        b[["actual", "mase_scale", "history_weeks"]],
    )
    np.testing.assert_allclose(a["naive_prediction"], b["prediction"])


def test_target_and_future_mutation_does_not_change_forecasts():
    original = history()
    changed = original.copy()
    origin = VALIDATION_WEEKS[3]
    changed.loc[origin:, :] += 10000
    before, after = walk_forward_residual(original), walk_forward_residual(changed)
    cols = ["week_start", "category", "prediction", "correction", "mase_scale", "train_rows"]
    assert_frame_equal(
        before.loc[before["week_start"] <= origin, cols],
        after.loc[after["week_start"] <= origin, cols],
    )


def test_reject_incomplete_development_calendar():
    with pytest.raises(ValueError, match="calendar"):
        walk_forward_residual(history().iloc[:-1])

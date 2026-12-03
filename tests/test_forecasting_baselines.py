"""Regression checks for temporal isolation, baseline calculations and metrics."""

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from forecasting_baselines import (
    BASELINES,
    DEVELOPMENT_WEEKS,
    VALIDATION_WEEKS,
    development_history,
    forecast_metrics,
    metric_table,
    walk_forward_baselines,
)
from forecasting_data import TRAIN_END, TRAIN_WEEKS, VALIDATION_END


def history():
    return pd.DataFrame(
        {"A": np.arange(1, 66), "B": np.arange(1, 66) * 2},
        index=DEVELOPMENT_WEEKS,
    )


def test_development_scope_and_test_rejection():
    sparse = pd.DataFrame({
        "week_start": DEVELOPMENT_WEEKS,
        "category": "A",
        "item_count": 2,
    })
    result = development_history(sparse)
    assert result.shape == (65, 1)
    assert result.index.equals(DEVELOPMENT_WEEKS)
    future = pd.DataFrame({
        "week_start": [VALIDATION_END], "category": ["A"], "item_count": [3],
    })
    with pytest.raises(ValueError, match="Test observations"):
        development_history(pd.concat([sparse, future], ignore_index=True))


def test_validation_only_category_cannot_enter_scope():
    train = pd.DataFrame({
        "week_start": TRAIN_WEEKS, "category": "A", "item_count": 2,
    })
    val = pd.DataFrame({
        "week_start": VALIDATION_WEEKS, "category": "Future", "item_count": 9999,
    })
    result = development_history(pd.concat([train, val], ignore_index=True))
    assert list(result.columns) == ["A"]
    assert result.loc[VALIDATION_WEEKS, "A"].eq(0).all()


def test_first_origin_predictions_and_scale():
    result = walk_forward_baselines(history())
    first = result.loc[
        (result["week_start"] == TRAIN_END) & (result["category"] == "A")
    ].set_index("model")
    assert first["prediction"].to_dict() == {
        "historical_mean": 25.0, "naive": 49.0,
        "moving_average_4": 47.5, "moving_average_8": 45.5,
    }
    assert first["actual"].eq(50).all()
    assert first["mase_scale"].eq(1).all()
    assert first["history_weeks"].eq(49).all()


def test_target_and_later_values_cannot_change_current_prediction():
    original = history()
    changed = original.copy()
    origin = VALIDATION_WEEKS[3]
    changed.loc[origin:, "A"] += 10000
    before = walk_forward_baselines(original)
    after = walk_forward_baselines(changed)
    columns = ["week_start", "category", "model", "prediction", "mase_scale"]
    assert_frame_equal(
        before.loc[before["week_start"] <= origin, columns],
        after.loc[after["week_start"] <= origin, columns],
    )
    next_week = VALIDATION_WEEKS[4]
    mask = (after["week_start"] == next_week) & (after["category"] == "A")
    assert after.loc[mask & (after["model"] == "naive"), "prediction"].iloc[0] == (
        changed.loc[origin, "A"]
    )


def test_all_models_share_origins_and_categories():
    result = walk_forward_baselines(history())
    assert set(result["model"]) == set(BASELINES)
    assert len(result) == 4 * 16 * 2
    assert not result.duplicated(["model", "week_start", "category"]).any()
    assert result.groupby("model").size().eq(32).all()
    assert result["history_weeks"].min() == 49
    assert result["history_weeks"].max() == 64


def test_reject_missing_week_and_negative_actual():
    with pytest.raises(ValueError, match="calendar"):
        walk_forward_baselines(history().iloc[1:])
    invalid = history()
    invalid.iloc[0, 0] = -1
    with pytest.raises(ValueError, match="nonnegative"):
        walk_forward_baselines(invalid)


def test_metrics_hand_calculation():
    frame = pd.DataFrame({
        "actual": [10, 20], "prediction": [8, 24], "mase_scale": [2, 4],
    })
    result = forecast_metrics(frame)
    assert result["MAE"] == pytest.approx(3)
    assert result["RMSE"] == pytest.approx(np.sqrt(10))
    assert result["WAPE_pct"] == pytest.approx(20)
    assert result["MASE"] == pytest.approx(1)
    assert result["bias"] == pytest.approx(1)
    assert result["MASE_n"] == 2


def test_zero_denominators_are_undefined():
    result = forecast_metrics(pd.DataFrame({
        "actual": [0], "prediction": [2], "mase_scale": [0],
    }))
    assert np.isnan(result["WAPE_pct"])
    assert np.isnan(result["MASE"])
    assert result["MASE_n"] == 0


def test_pooled_metrics_are_computed_from_observations():
    frame = pd.DataFrame({
        "model": ["m", "m"], "category": ["a", "b"],
        "actual": [10, 90], "prediction": [0, 90], "mase_scale": [1, 0],
    })
    result = metric_table(frame).iloc[0]
    assert result["WAPE_pct"] == pytest.approx(10)
    assert result["MASE"] == pytest.approx(10)
    assert result["MASE_n"] == 1

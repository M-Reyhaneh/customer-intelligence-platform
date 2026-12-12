"""Regression tests for causal features and global model evaluation."""

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from forecasting_baselines import DEVELOPMENT_WEEKS, VALIDATION_WEEKS
from forecasting_data import TRAIN_END, WEEKS
from forecasting_ml import (
    FEATURES,
    ML_MODELS,
    NUMERIC_FEATURES,
    features_at_origin,
    make_model,
    supervised_history,
    walk_forward_ml,
)


def history():
    return pd.DataFrame(
        {"A": np.arange(1, 66), "B": np.arange(1, 66) * 10},
        index=DEVELOPMENT_WEEKS,
    )


def test_features_match_hand_calculation_and_category_isolation():
    x = features_at_origin(history().iloc[:8]).set_index("category")
    assert x.loc["A", "lag_1"] == 8
    assert x.loc["A", "lag_2"] == 7
    assert x.loc["A", "lag_4"] == 5
    assert x.loc["A", "lag_8"] == 1
    assert x.loc["A", "rolling_mean_4"] == pytest.approx(6.5)
    assert x.loc["A", "rolling_mean_8"] == pytest.approx(4.5)
    assert x.loc["A", "rolling_std_4"] == pytest.approx(np.std([5, 6, 7, 8], ddof=1))
    assert x.loc["A", "momentum_1"] == 1
    assert x.loc["B", "lag_1"] == 80
    assert x.loc["B", "rolling_mean_4"] == pytest.approx(65)
    assert x["week_index"].eq(8).all()
    assert x["week_start"].eq(DEVELOPMENT_WEEKS[8]).all()
    assert "actual" not in FEATURES


def test_warmup_and_label_alignment():
    rows = supervised_history(history())
    assert len(rows) == 57 * 2
    assert rows["week_start"].min() == DEVELOPMENT_WEEKS[8]
    first = rows.iloc[0]
    assert first["lag_1"] == 8
    assert first["actual"] == 9
    assert len(rows.loc[rows["week_start"] < TRAIN_END]) == 41 * 2
    assert rows.loc[:, list(FEATURES)].notna().all().all()


def test_feature_rows_unchanged_by_target_and_future_mutation():
    original = history()
    modified = original.copy()
    origin = VALIDATION_WEEKS[3]
    modified.loc[origin:, :] += 10000
    before, after = supervised_history(original), supervised_history(modified)
    cols = ["week_start", *FEATURES]
    assert_frame_equal(
        before.loc[before["week_start"] <= origin, cols],
        after.loc[after["week_start"] <= origin, cols],
    )
    assert not before["actual"].equals(after["actual"])


def test_invalid_history():
    with pytest.raises(ValueError, match="eight"):
        features_at_origin(history().iloc[:7])
    with pytest.raises(ValueError, match="calendar"):
        supervised_history(history().drop(DEVELOPMENT_WEEKS[1]))
    future = pd.DataFrame({"A": 1, "B": 2}, index=WEEKS)
    with pytest.raises(ValueError, match="development"):
        supervised_history(future)
    invalid = history()
    invalid.iloc[0, 0] = -1
    with pytest.raises(ValueError, match="nonnegative"):
        supervised_history(invalid)


def test_ridge_preprocessing_fitted_on_supplied_training_rows():
    rows = supervised_history(history())
    train = rows.loc[rows["week_start"] < TRAIN_END]
    model = make_model("global_ridge")
    model.fit(train.loc[:, list(FEATURES)], train["actual"])
    scaler = model.named_steps["preprocessing"].named_transformers_["numeric"]
    np.testing.assert_allclose(
        scaler.mean_, train.loc[:, list(NUMERIC_FEATURES)].mean().to_numpy(),
    )


def test_fresh_pipeline_and_fixed_model_settings():
    first = make_model("global_ridge")
    second = make_model("global_ridge")
    assert first is not second
    assert first.named_steps["regressor"].alpha == 10
    assert make_model("global_tree").named_steps["regressor"].max_depth == 4
    with pytest.raises(ValueError, match="Unknown"):
        make_model("unknown")


def test_walk_forward_coverage_and_finite_predictions():
    result = walk_forward_ml(history())
    assert len(result) == 16 * 2 * len(ML_MODELS)
    assert set(result["model"]) == set(ML_MODELS)
    assert not result.duplicated(["model", "week_start", "category"]).any()
    assert result.groupby("model").size().eq(32).all()
    assert result["train_rows"].min() == 41 * 2
    assert result["train_rows"].max() == 56 * 2
    assert np.isfinite(result["prediction"]).all()
    assert result["prediction"].ge(0).all()


def test_walk_forward_predictions_do_not_use_target_or_future():
    original = history()
    changed = original.copy()
    origin = VALIDATION_WEEKS[3]
    changed.loc[origin:, :] += 10000
    before, after = walk_forward_ml(original), walk_forward_ml(changed)
    cols = ["week_start", "category", "model", "prediction", "mase_scale", "train_rows"]
    assert_frame_equal(
        before.loc[before["week_start"] <= origin, cols],
        after.loc[after["week_start"] <= origin, cols],
    )

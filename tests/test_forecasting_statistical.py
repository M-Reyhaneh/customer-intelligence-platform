"""Check smoothing recursions, parameter fitting and temporal isolation."""

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from forecasting_baselines import DEVELOPMENT_WEEKS, VALIDATION_WEEKS
from forecasting_statistical import (
    ALPHAS,
    BETAS,
    MODELS,
    PHIS,
    fit_smoothing,
    smoothing_forecast,
    walk_forward_statistical,
)


def history():
    return pd.DataFrame({"A": np.arange(1, 66)}, index=DEVELOPMENT_WEEKS)


def test_ses_hand_calculation():
    prediction, mse = smoothing_forecast([10, 14], alpha=0.5)
    assert prediction == pytest.approx(12)
    assert mse == pytest.approx(16)


def test_holt_hand_calculation():
    prediction, mse = smoothing_forecast([10, 14], alpha=0.5, beta=0.5)
    assert prediction == pytest.approx(13)
    assert mse == pytest.approx(16)


def test_damped_holt_hand_calculation():
    prediction, mse = smoothing_forecast([10, 14], alpha=0.5, beta=0.5, phi=0.9)
    assert prediction == pytest.approx(12.9)
    assert mse == pytest.approx(16)


def test_constant_series_and_ties():
    for model in MODELS:
        fitted = fit_smoothing([7] * 10, model)
        assert fitted["prediction"] == pytest.approx(7)
        assert fitted["fit_mse"] == pytest.approx(0)
        assert fitted["alpha"] == ALPHAS[0]


def test_ses_alpha_one_is_last_observation():
    assert smoothing_forecast([3, 8, 5], alpha=1)[0] == pytest.approx(5)


def test_fit_search_matches_grid_minimum():
    x = [10, 12, 7, 18, 15, 22]
    fitted = fit_smoothing(x, "damped_holt")
    expected = min(
        smoothing_forecast(x, a, b, p)[1]
        for a in ALPHAS for b in BETAS for p in PHIS
    )
    assert fitted["fit_mse"] == pytest.approx(expected)
    assert fitted["prediction"] >= 0


def test_negative_forecast_is_clipped():
    prediction, _ = smoothing_forecast([100, 1, 0], alpha=1, beta=1)
    assert prediction == 0


def test_invalid_inputs_and_model():
    with pytest.raises(ValueError):
        smoothing_forecast([1, np.nan], alpha=0.5)
    with pytest.raises(ValueError):
        smoothing_forecast([1, 2], alpha=1.1)
    with pytest.raises(ValueError):
        fit_smoothing([1, 2], "unknown")
    with pytest.raises(ValueError, match="calendar"):
        walk_forward_statistical(history().iloc[1:])


def test_walk_forward_coverage_and_future_invariance():
    original = history()
    changed = original.copy()
    origin = VALIDATION_WEEKS[3]
    changed.loc[origin:, "A"] += 10000
    before = walk_forward_statistical(original)
    after = walk_forward_statistical(changed)
    assert len(before) == 16 * len(MODELS)
    assert before.groupby("model").size().eq(16).all()
    assert not before.duplicated(["model", "week_start", "category"]).any()
    assert before["history_weeks"].min() == 49
    assert before["history_weeks"].max() == 64
    columns = ["week_start", "category", "model", "prediction", "fit_mse",
               "alpha", "beta", "phi", "mase_scale"]
    assert_frame_equal(
        before.loc[before["week_start"] <= origin, columns],
        after.loc[after["week_start"] <= origin, columns],
    )

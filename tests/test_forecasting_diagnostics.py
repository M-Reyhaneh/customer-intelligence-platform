"""Deterministic checks for training-only time series diagnostics."""

import numpy as np
import pandas as pd
import pytest

from forecasting_data import TRAIN_END, TRAIN_WEEKS
from forecasting_diagnostics import (
    autocorrelation,
    build_training_history,
    partial_autocorrelation,
    summarize_series,
)


def test_training_grid_has_no_future_and_fills_missing_week():
    weekly = pd.DataFrame({
        "week_start": TRAIN_WEEKS[:45], "category": "A", "item_count": 3,
    })
    history = build_training_history(weekly)
    assert len(history) == 49
    assert history["week_start"].max() < TRAIN_END
    assert history["item_count"].sum() == 135
    assert history["item_count"].tail(4).eq(0).all()


def test_training_history_rejects_future():
    weekly = pd.DataFrame({
        "week_start": [TRAIN_WEEKS[0], TRAIN_END],
        "category": ["A", "A"], "item_count": [3, 4],
    })
    with pytest.raises(ValueError, match="training observations only"):
        build_training_history(weekly)


def test_acf_matches_hand_calculation():
    np.testing.assert_allclose(autocorrelation([1, 2, 3], 2), [1, 0, -.5])


def test_pacf_matches_independent_lag_regression():
    x = np.array([2, 4, 3, 7, 5, 8, 6, 10, 7, 11], dtype=float)
    design = np.column_stack([np.ones(8), x[1:-1], x[:-2]])
    expected = np.linalg.solve(design.T @ design, design.T @ x[2:])[-1]
    assert partial_autocorrelation(x, 2)[2] == pytest.approx(expected)


def test_constant_series_correlations_are_undefined():
    x = np.ones(49)
    assert np.isnan(autocorrelation(x)).all()
    assert np.isnan(partial_autocorrelation(x)).all()


def test_rank_deficient_pacf_is_undefined():
    assert np.isnan(partial_autocorrelation(np.arange(20), 2)[2])


def test_linear_trend_and_differencing():
    stats = summarize_series(np.arange(49) * 3 + 10)
    assert stats["trend_items_per_week"] == pytest.approx(3)
    assert stats["diff_std"] == pytest.approx(0)
    assert stats["late_mean"] > stats["early_mean"]


def test_invalid_diagnostics_inputs():
    with pytest.raises(ValueError):
        autocorrelation([1, np.nan, 3], 1)
    with pytest.raises(ValueError):
        partial_autocorrelation([1, 2, 3, 4, 5], 2)

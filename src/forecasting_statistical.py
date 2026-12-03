"""Bounded nonseasonal exponential smoothing with past-only parameter fitting."""

from itertools import product

import numpy as np
import pandas as pd

from forecasting_baselines import DEVELOPMENT_WEEKS, VALIDATION_WEEKS
from forecasting_data import TRAIN_END

MODELS = ("ses", "holt", "damped_holt")
ALPHAS = (0.2, 0.4, 0.6, 0.8, 1.0)
BETAS = (0.1, 0.3, 0.5)
PHIS = (0.8, 0.9, 0.98)


def _values(values):
    x = np.asarray(values, dtype=float)
    if x.ndim != 1 or len(x) < 2 or not np.isfinite(x).all() or (x < 0).any():
        raise ValueError("Expected at least two finite nonnegative observations.")
    return x


def _run_smoothing(x, alpha, beta, phi):
    """Initialize level from first observation and trend at zero.

    Score each one-step prediction before updating states with its observation.
    Clip predictions, not states, to respect the nonnegative count target.
    """
    level, trend = float(x[0]), 0.0
    sse = 0.0
    for actual in x[1:]:
        forecast = max(0.0, level + phi * trend)
        sse += (float(actual) - forecast) ** 2
        projected_level = level + phi * trend
        # Innovation form preserves a constant series without rounding drift.
        new_level = actual if alpha == 1 else projected_level + alpha * (actual - projected_level)
        trend = beta * (new_level - level) + (1 - beta) * phi * trend
        level = new_level
    return float(max(0.0, level + phi * trend)), float(sse / (len(x) - 1))


def smoothing_forecast(values, alpha, beta=0.0, phi=1.0):
    """Return next-week prediction and historical one-step MSE for fixed parameters."""
    x = _values(values)
    if not (0 < alpha <= 1 and 0 <= beta <= 1 and 0 < phi <= 1):
        raise ValueError("Invalid smoothing parameters.")
    return _run_smoothing(x, alpha, beta, phi)


def fit_smoothing(values, model):
    """Select parameters by historical one-step MSE, using a fixed small grid.

    Ties retain the first grid candidate. The grid and initialization are
    design choices, not a claim of maximum-likelihood ETS estimation.
    """
    x = _values(values)
    if model == "ses":
        candidates = product(ALPHAS, (0.0,), (1.0,))
    elif model == "holt":
        candidates = product(ALPHAS, BETAS, (1.0,))
    elif model == "damped_holt":
        candidates = product(ALPHAS, BETAS, PHIS)
    else:
        raise ValueError(f"Unknown smoothing model: {model}")
    best = None
    for alpha, beta, phi in candidates:
        prediction, mse = _run_smoothing(x, alpha, beta, phi)
        if best is None or mse < best["fit_mse"]:
            best = {
                "prediction": prediction, "fit_mse": mse,
                "alpha": alpha, "beta": beta, "phi": phi,
            }
    return best


def walk_forward_statistical(history: pd.DataFrame) -> pd.DataFrame:
    """Fit each category and method at each validation origin using past only."""
    if not history.index.equals(DEVELOPMENT_WEEKS):
        raise ValueError("Expected the complete chronological development calendar.")
    if history.empty or not history.columns.is_unique:
        raise ValueError("Expected nonempty, unique category columns.")
    values = history.to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Expected finite nonnegative actuals.")
    scale = history.loc[history.index < TRAIN_END].diff().abs().iloc[1:].mean()
    records = []
    for origin in VALIDATION_WEEKS:
        past = history.loc[history.index < origin]
        for category in history.columns:
            for model in MODELS:
                fitted = fit_smoothing(past[category], model)
                records.append({
                    "week_start": origin,
                    "category": category,
                    "model": model,
                    "history_weeks": len(past),
                    "actual": float(history.loc[origin, category]),
                    "mase_scale": float(scale[category]),
                    **fitted,
                })
    return pd.DataFrame(records)

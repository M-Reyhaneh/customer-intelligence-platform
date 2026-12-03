"""Training-only exploratory diagnostics for weekly recorded item counts."""

import numpy as np
import pandas as pd

from forecasting_data import (
    TRAIN_END,
    TRAIN_WEEKS,
    training_category_profile,
    validate_weekly_items,
)


def build_training_history(weekly: pd.DataFrame) -> pd.DataFrame:
    """Construct only the training grid using the established category policy."""
    frame = validate_weekly_items(weekly)
    if (frame["week_start"] >= TRAIN_END).any():
        raise ValueError("Diagnostics accept initial training observations only.")
    profile = training_category_profile(frame)
    categories = profile.loc[profile["selected"], "category"].tolist()
    if not categories:
        raise ValueError("No eligible training categories.")
    grid = pd.MultiIndex.from_product(
        [TRAIN_WEEKS, categories], names=["week_start", "category"]
    )
    observed = frame.set_index(["week_start", "category"])["item_count"]
    return observed.reindex(grid, fill_value=0).rename("item_count").reset_index()


def _series(values, max_lag):
    x = np.asarray(values, dtype=float)
    if x.ndim != 1 or len(x) < 3 or not np.isfinite(x).all():
        raise ValueError("Expected a finite one-dimensional series of length >= 3.")
    if not isinstance(max_lag, int) or not 1 <= max_lag < len(x):
        raise ValueError("Invalid maximum lag.")
    return x


def autocorrelation(values, max_lag: int = 12) -> np.ndarray:
    """Sample ACF with a common denominator (biased autocovariance convention)."""
    x = _series(values, max_lag)
    centered = x - x.mean()
    denom = centered @ centered
    if denom == 0:
        return np.full(max_lag + 1, np.nan)
    return np.array([1.0] + [
        (centered[k:] @ centered[:-k]) / denom
        for k in range(1, max_lag + 1)
    ])


def partial_autocorrelation(values, max_lag: int = 12) -> np.ndarray:
    """OLS PACF: coefficient of lag k in regression on lags 1..k and intercept."""
    x = _series(values, max_lag)
    if len(x) - max_lag <= max_lag + 1:
        raise ValueError("Too few observations for the largest lag regression.")
    if np.all(x == x[0]):
        return np.full(max_lag + 1, np.nan)
    result = [1.0]
    for k in range(1, max_lag + 1):
        target = x[k:]
        design = np.column_stack(
            [np.ones(len(target))] + [x[k-j:len(x)-j] for j in range(1, k+1)]
        )
        coef, _, rank, _ = np.linalg.lstsq(design, target, rcond=None)
        result.append(coef[-1] if rank == design.shape[1] else np.nan)
    return np.array(result)


def summarize_series(values) -> dict:
    """Descriptive trend and variability, not formal stationarity inference."""
    x = np.asarray(values, dtype=float)
    if x.ndim != 1 or len(x) < 4 or not np.isfinite(x).all():
        raise ValueError("Expected a finite series of length >= 4.")
    midpoint = len(x) // 2
    first, second = x[:midpoint], x[midpoint:]
    return {
        "mean_items": float(x.mean()),
        "std_items": float(x.std(ddof=1)),
        "trend_items_per_week": float(np.polyfit(np.arange(len(x)), x, 1)[0]),
        "early_mean": float(first.mean()),
        "late_mean": float(second.mean()),
        "early_std": float(first.std(ddof=1)),
        "late_std": float(second.std(ddof=1)),
        "diff_std": float(np.diff(x).std(ddof=1)),
    }

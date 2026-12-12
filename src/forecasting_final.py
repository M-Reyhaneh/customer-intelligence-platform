"""Frozen last-week naive evaluation on the historical holdout."""

import numpy as np
import pandas as pd

from forecasting_baselines import DEVELOPMENT_WEEKS, VALIDATION_WEEKS
from forecasting_data import TRAIN_END, VALIDATION_END, WEEKS, build_weekly_panel

SELECTED_CATEGORIES = (
    "bed_bath_table", "sports_leisure", "furniture_decor", "health_beauty",
    "computers_accessories", "housewares", "toys", "garden_tools",
    "watches_gifts", "cool_stuff",
)
TEST_WEEKS = WEEKS[WEEKS >= VALIDATION_END]


def final_history(weekly):
    """Build the panel and verify the frozen category scope."""
    panel = build_weekly_panel(weekly)
    history = panel.pivot(index="week_start", columns="category", values="item_count")
    if set(history.columns) != set(SELECTED_CATEGORIES):
        raise ValueError("Category scope differs from frozen development decision.")
    return history.loc[:, list(SELECTED_CATEGORIES)]


def evaluate_naive(history, split):
    """Predict each target from the preceding completed week, using fixed train scales."""
    if split not in ("validation", "test"):
        raise ValueError("Expected validation or test.")
    expected = DEVELOPMENT_WEEKS if split == "validation" else WEEKS
    origins = VALIDATION_WEEKS if split == "validation" else TEST_WEEKS
    if not history.index.equals(expected):
        raise ValueError("Expected the complete calendar for the requested split.")
    if not history.columns.is_unique or set(history.columns) != set(SELECTED_CATEGORIES):
        raise ValueError("Expected frozen category scope.")
    values = history.to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any() or (values % 1 != 0).any():
        raise ValueError("Expected finite nonnegative integer counts.")
    scales = history.loc[history.index < TRAIN_END].diff().abs().iloc[1:].mean()
    rows = []
    for origin in origins:
        past = history.loc[history.index < origin]
        forecast = past.iloc[-1]
        actual = history.loc[origin]
        for category in SELECTED_CATEGORIES:
            rows.append({
                "week_start": origin, "category": category, "split": split,
                "model": "naive", "history_weeks": len(past),
                "actual": float(actual[category]), "prediction": float(forecast[category]),
                "mase_scale": float(scales[category]),
            })
    return pd.DataFrame(rows)

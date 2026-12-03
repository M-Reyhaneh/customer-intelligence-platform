"""One-week-ahead validation baselines and shared forecast error metrics."""

import numpy as np
import pandas as pd

from forecasting_data import (
    TRAIN_END,
    VALIDATION_END,
    WEEKS,
    training_category_profile,
    validate_weekly_items,
)

VALIDATION_WEEKS = WEEKS[(WEEKS >= TRAIN_END) & (WEEKS < VALIDATION_END)]
DEVELOPMENT_WEEKS = WEEKS[WEEKS < VALIDATION_END]
BASELINES = ("historical_mean", "naive", "moving_average_4", "moving_average_8")


def development_history(weekly: pd.DataFrame) -> pd.DataFrame:
    """Complete only training + validation weeks; reject test observations."""
    frame = validate_weekly_items(weekly)
    if (frame["week_start"] >= VALIDATION_END).any():
        raise ValueError("Test observations are not allowed during development.")
    profile = training_category_profile(frame)
    categories = profile.loc[profile["selected"], "category"].tolist()
    if not categories:
        raise ValueError("No eligible training categories.")
    grid = pd.MultiIndex.from_product(
        [DEVELOPMENT_WEEKS, categories], names=["week_start", "category"]
    )
    observed = frame.set_index(["week_start", "category"])["item_count"]
    return observed.reindex(grid, fill_value=0).unstack("category")


def walk_forward_baselines(history: pd.DataFrame) -> pd.DataFrame:
    """At each Monday forecast from completed weeks, then reveal the actual."""
    if not history.index.equals(DEVELOPMENT_WEEKS):
        raise ValueError("Expected the complete chronological development calendar.")
    if history.empty or not history.columns.is_unique:
        raise ValueError("Expected nonempty, unique category columns.")
    values = history.to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Expected finite nonnegative actuals.")
    train = history.loc[history.index < TRAIN_END]
    scale = train.diff().abs().iloc[1:].mean()
    records = []
    for origin in VALIDATION_WEEKS:
        past = history.loc[history.index < origin]
        # Each method sees exactly the same information available at origin.
        predictions = {
            "historical_mean": past.mean(),
            "naive": past.iloc[-1],
            "moving_average_4": past.tail(4).mean(),
            "moving_average_8": past.tail(8).mean(),
        }
        actual = history.loc[origin]
        for model, forecast in predictions.items():
            for category in history.columns:
                records.append({
                    "week_start": origin,
                    "category": category,
                    "model": model,
                    "history_weeks": len(past),
                    "actual": float(actual[category]),
                    "prediction": float(forecast[category]),
                    "mase_scale": float(scale[category]),
                })
    return pd.DataFrame(records)


def forecast_metrics(predictions: pd.DataFrame) -> dict:
    """Compute pooled observation-level metrics; MASE uses fixed train scales.

    Bias = prediction - actual. WAPE and MASE are undefined when their
    denominators are zero. MASE averages only observations with positive scales.
    """
    actual = predictions["actual"].to_numpy(dtype=float)
    forecast = predictions["prediction"].to_numpy(dtype=float)
    scale = predictions["mase_scale"].to_numpy(dtype=float)
    if (
        len(actual) == 0
        or not np.isfinite(actual).all()
        or not np.isfinite(forecast).all()
        or not np.isfinite(scale).all()
        or (actual < 0).any()
        or (forecast < 0).any()
        or (scale < 0).any()
    ):
        raise ValueError("Expected nonempty finite nonnegative actuals, forecasts and scales.")
    error = forecast - actual
    absolute = np.abs(error)
    valid = scale > 0
    return {
        "n": len(actual),
        "MAE": float(absolute.mean()),
        "RMSE": float(np.sqrt(np.mean(error ** 2))),
        "WAPE_pct": float(100 * absolute.sum() / actual.sum()) if actual.sum() else np.nan,
        "MASE": float(np.mean(absolute[valid] / scale[valid])) if valid.any() else np.nan,
        "MASE_n": int(valid.sum()),
        "bias": float(error.mean()),
    }


def metric_table(predictions: pd.DataFrame, by=("model",)) -> pd.DataFrame:
    """Aggregate without averaging category-level WAPE or RMSE."""
    rows = []
    for key, group in predictions.groupby(list(by), sort=True):
        if not isinstance(key, tuple):
            key = (key,)
        rows.append({**dict(zip(by, key)), **forecast_metrics(group)})
    return pd.DataFrame(rows)

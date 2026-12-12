"""Past-only features and two bounded global regression candidates."""

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeRegressor

from forecasting_baselines import DEVELOPMENT_WEEKS, VALIDATION_WEEKS
from forecasting_data import TRAIN_END

LOOKBACK = 8
NUMERIC_FEATURES = (
    "lag_1", "lag_2", "lag_4", "lag_8",
    "rolling_mean_4", "rolling_mean_8", "rolling_std_4",
    "momentum_1", "week_index",
)
FEATURES = ("category", *NUMERIC_FEATURES)
ML_MODELS = ("global_ridge", "global_tree")


def _validate_history(history):
    if not 0 < len(history) <= len(DEVELOPMENT_WEEKS):
        raise ValueError("Expected a nonempty development calendar prefix.")
    if not history.index.equals(DEVELOPMENT_WEEKS[:len(history)]):
        raise ValueError("Expected a complete chronological development calendar prefix.")
    if history.empty or not history.columns.is_unique:
        raise ValueError("Expected nonempty, unique category columns.")
    if not all(isinstance(c, str) and c.strip() for c in history.columns):
        raise ValueError("Expected nonempty string category names.")
    values = history.to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Expected finite nonnegative counts.")


def features_at_origin(past):
    """Build next-week features from completed weeks only; no target input."""
    _validate_history(past)
    if len(past) < LOOKBACK:
        raise ValueError("At least eight completed weeks are required.")
    origin = past.index[-1] + pd.Timedelta(weeks=1)
    x = pd.DataFrame({
        "category": past.columns.to_numpy(),
        "week_start": origin,
        "lag_1": past.iloc[-1].to_numpy(dtype=float),
        "lag_2": past.iloc[-2].to_numpy(dtype=float),
        "lag_4": past.iloc[-4].to_numpy(dtype=float),
        "lag_8": past.iloc[-8].to_numpy(dtype=float),
        "rolling_mean_4": past.tail(4).mean().to_numpy(),
        "rolling_mean_8": past.tail(8).mean().to_numpy(),
        "rolling_std_4": past.tail(4).std(ddof=1).to_numpy(),
        "week_index": len(past),
    })
    x["momentum_1"] = x["lag_1"] - x["lag_2"]
    return x[["week_start", *FEATURES]]


def supervised_history(history):
    """Create labeled rows; the first eight weeks are feature warm-up only."""
    _validate_history(history)
    if len(history) <= LOOKBACK:
        raise ValueError("Need at least nine weeks to construct labeled rows.")
    rows = []
    for i in range(LOOKBACK, len(history)):
        x = features_at_origin(history.iloc[:i])
        x["actual"] = history.iloc[i].to_numpy(dtype=float)
        rows.append(x)
    return pd.concat(rows, ignore_index=True)


def make_model(model):
    """Return a fresh pipeline with fixed, predeclared hyperparameters."""
    if model == "global_ridge":
        numeric = StandardScaler()
        estimator = Ridge(alpha=10.0)
    elif model == "global_tree":
        numeric = "passthrough"
        estimator = DecisionTreeRegressor(
            max_depth=4, min_samples_leaf=10, random_state=42,
        )
    else:
        raise ValueError(f"Unknown ML model: {model}")
    preprocessing = ColumnTransformer([
        ("numeric", numeric, list(NUMERIC_FEATURES)),
        ("category", OneHotEncoder(handle_unknown="error", sparse_output=False),
         ["category"]),
    ])
    return Pipeline([("preprocessing", preprocessing), ("regressor", estimator)])


def walk_forward_ml(history):
    """Refit pooled models and preprocessing at each origin on earlier labels."""
    _validate_history(history)
    if not history.index.equals(DEVELOPMENT_WEEKS):
        raise ValueError("Expected the complete development calendar.")
    labeled = supervised_history(history)
    scale = history.loc[history.index < TRAIN_END].diff().abs().iloc[1:].mean()
    records = []
    for origin in VALIDATION_WEEKS:
        train = labeled.loc[labeled["week_start"] < origin]
        current = labeled.loc[labeled["week_start"] == origin]
        x_train = train.loc[:, list(FEATURES)]
        x_current = current.loc[:, list(FEATURES)]
        for model in ML_MODELS:
            pipeline = make_model(model)
            pipeline.fit(x_train, train["actual"])
            forecast = np.maximum(0.0, pipeline.predict(x_current))
            for category, actual, prediction in zip(
                current["category"], current["actual"], forecast, strict=True,
            ):
                records.append({
                    "week_start": origin, "category": category, "model": model,
                    "history_weeks": len(history.loc[history.index < origin]),
                    "train_rows": len(train), "actual": float(actual),
                    "prediction": float(prediction), "mase_scale": float(scale[category]),
                })
    return pd.DataFrame(records)


RESIDUAL_MODEL = "residual_ridge"


def predict_residual_ridge(train, current):
    """Fit Ridge on signed naive residuals and return corrections and counts.

    Current rows need features only. Negative corrections are allowed;
    clipping applies only after adding the naive forecast.
    """
    x_train = train.loc[:, list(FEATURES)]
    x_current = current.loc[:, list(FEATURES)]
    target = train["actual"] - train["lag_1"]
    pipeline = make_model("global_ridge")
    pipeline.fit(x_train, target)
    correction = pipeline.predict(x_current)
    forecast = np.maximum(0.0, current["lag_1"].to_numpy(dtype=float) + correction)
    return correction, forecast


def walk_forward_residual(history):
    """Evaluate a fixed residual Ridge configuration on validation only."""
    _validate_history(history)
    if not history.index.equals(DEVELOPMENT_WEEKS):
        raise ValueError("Expected the complete development calendar.")
    labeled = supervised_history(history)
    scale = history.loc[history.index < TRAIN_END].diff().abs().iloc[1:].mean()
    records = []
    for origin in VALIDATION_WEEKS:
        train = labeled.loc[labeled["week_start"] < origin]
        current = labeled.loc[labeled["week_start"] == origin]
        corrections, predictions = predict_residual_ridge(
            train, current.loc[:, list(FEATURES)],
        )
        for category, actual, naive, correction, prediction in zip(
            current["category"], current["actual"], current["lag_1"],
            corrections, predictions, strict=True,
        ):
            records.append({
                "week_start": origin, "category": category, "model": RESIDUAL_MODEL,
                "history_weeks": len(history.loc[history.index < origin]),
                "train_rows": len(train), "actual": float(actual),
                "naive_prediction": float(naive), "correction": float(correction),
                "prediction": float(prediction), "mase_scale": float(scale[category]),
            })
    return pd.DataFrame(records)

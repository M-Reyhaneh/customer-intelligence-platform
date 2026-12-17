"""Exploratory models. No access to the historical test split."""

from math import ceil

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from xgboost import XGBRegressor

from forecasting_baselines import (
    DEVELOPMENT_WEEKS,
    VALIDATION_WEEKS,
    development_history,
    metric_table,
    walk_forward_baselines,
)
from forecasting_data import MAX_CATEGORIES, TRAIN_END, TRAIN_WEEKS
from forecasting_final import SELECTED_CATEGORIES
from forecasting_ml import FEATURES, make_model, supervised_history

INNER = TRAIN_WEEKS[-8:]
COMMON = VALIDATION_WEEKS.intersection(DEVELOPMENT_WEEKS[52:])
SEASONAL = "seasonal_naive_52"
FAMILIES = ("global_ridge", "global_tree", "lightgbm", "xgboost")


def panels(weekly):
    """Freeze each category universe before its own first prediction."""
    outer = development_history(weekly)
    if set(outer.columns) != set(SELECTED_CATEGORIES):
        raise ValueError("Frozen category scope changed")
    first = INNER[0]
    train = weekly.loc[weekly.week_start < TRAIN_END]
    prefix = train.loc[(train.week_start < first) & (train.category != "Unknown")]
    profile = prefix.groupby("category").item_count.agg(["sum", "size"])
    eligible = profile[profile["size"] >= ceil(0.9 * (len(TRAIN_WEEKS) - len(INNER)))]
    names = (
        eligible.sort_values("sum", ascending=False, kind="stable")
        .head(MAX_CATEGORIES)
        .index
    )
    if names.empty:
        raise ValueError("No eligible categories for inner tuning")
    inner = train.pivot(index="week_start", columns="category", values="item_count")
    return inner.reindex(index=TRAIN_WEEKS, columns=names).fillna(0), outer


def baselines(history):
    naive = walk_forward_baselines(history).query("model == 'naive'").copy()
    seasonal = naive.loc[naive.week_start.isin(COMMON)].copy()
    shifted = history.shift(52)
    seasonal["prediction"] = [
        shifted.at[w, c]
        for w, c in zip(seasonal.week_start, seasonal.category, strict=True)
    ]
    seasonal["model"] = SEASONAL
    return pd.concat([naive, seasonal], ignore_index=True)


def pipeline_for(family, seed, params):
    if family not in FAMILIES:
        raise ValueError("Unknown model family")
    if family == "global_ridge":
        pipe = make_model(family)
    else:
        pipe = make_model("global_tree")
        base = {
            "n_estimators": 60,
            "learning_rate": 0.05,
            "max_depth": 4,
            "random_state": seed,
            "n_jobs": 1,
        }
        if family == "lightgbm":
            estimator = LGBMRegressor(
                **base,
                num_leaves=12,
                verbosity=-1,
                deterministic=True,
                force_col_wise=True,
            )
            pipe.set_params(regressor=estimator)
            pipe.named_steps["preprocessing"].set_output(transform="pandas")
        elif family == "xgboost":
            pipe.set_params(
                regressor=XGBRegressor(
                    **base, tree_method="hist", objective="reg:squarederror"
                )
            )
        else:
            pipe.set_params(regressor__random_state=seed)
    pipe.named_steps["regressor"].set_params(**params)
    return pipe


def suggest(trial, family):
    if family == "global_ridge":
        return {"alpha": trial.suggest_float("alpha", 0.01, 1000, log=True)}
    depth = trial.suggest_int("max_depth", 2, 6)
    params = {"max_depth": depth}
    if family == "global_tree":
        params["min_samples_leaf"] = trial.suggest_int("min_samples_leaf", 4, 32)
    else:
        params["n_estimators"] = trial.suggest_int("n_estimators", 30, 120, step=15)
        params["learning_rate"] = trial.suggest_float(
            "learning_rate", 0.02, 0.25, log=True
        )
        if family == "lightgbm":
            params["num_leaves"] = trial.suggest_int("num_leaves", 3, min(31, 2**depth))
        else:
            params["min_child_weight"] = trial.suggest_int("min_child_weight", 1, 20)
    return params


def folds(history, origins):
    """Cache untransformed past-only features. Fit transforms within each fold."""
    if not (
        history.index.equals(TRAIN_WEEKS)
        and origins.equals(INNER)
        or history.index.equals(DEVELOPMENT_WEEKS)
        and origins.equals(VALIDATION_WEEKS)
    ):
        raise ValueError("Unexpected history or origins")
    data = supervised_history(history)
    scale = history.loc[history.index < origins[0]].diff().abs().mean()
    result = []
    for week in origins:
        past = data[data.week_start < week]
        now = data[data.week_start == week]
        target = now[["week_start", "category", "actual"]].copy()
        target["mase_scale"] = now.category.map(scale)
        result.append((past[list(FEATURES)], past.actual, now[list(FEATURES)], target))
    return result


def predict(splits, family, seed, params, name):
    parts = []
    importance = []
    for x, y, now, target in splits:
        pipe = pipeline_for(family, seed, params)
        pipe.fit(x, y)
        values = np.maximum(0.0, pipe.predict(now))
        parts.append(target.assign(prediction=values, model=name))
        estimator = pipe.named_steps["regressor"]
        if hasattr(estimator, "feature_importances_"):
            names = pipe.named_steps["preprocessing"].get_feature_names_out()
            importance.append(pd.Series(estimator.feature_importances_, index=names))
    return pd.concat(parts, ignore_index=True), pd.DataFrame(importance)


def compare(predictions, models):
    """Use identical keys and labels within each comparison."""
    reference = predictions.query("model == 'naive'").set_index(
        ["week_start", "category"]
    )
    if set(predictions.model) != set(models):
        raise ValueError("Missing model")
    for name, rows in predictions.groupby("model"):
        dates = COMMON if name == SEASONAL else VALIDATION_WEEKS
        keys = pd.MultiIndex.from_product([dates, SELECTED_CATEGORIES])
        actual = rows.set_index(["week_start", "category"])
        if not actual.index.is_unique or not actual.index.sort_values().equals(
            keys.sort_values()
        ):
            raise ValueError("Duplicate or missing forecast")
        for field in ("actual", "mase_scale"):
            if not np.array_equal(actual.loc[keys, field], reference.loc[keys, field]):
                raise ValueError("Misaligned labels or scales")

    def table(frame):
        result = metric_table(frame)
        result["MAE_minus_naive"] = (
            result.MAE - result.loc[result.model == "naive", "MAE"].item()
        )
        return result.sort_values("MAE")

    return table(predictions[predictions.model != SEASONAL]), table(
        predictions[predictions.week_start.isin(COMMON)]
    )

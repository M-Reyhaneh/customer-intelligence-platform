"""Prepare the fixed weekly forecasting panel without future-based category selection."""

import numpy as np
import pandas as pd

START = pd.Timestamp("2017-02-06")
TRAIN_END = pd.Timestamp("2018-01-15")
VALIDATION_END = pd.Timestamp("2018-05-07")
END = pd.Timestamp("2018-08-27")
WEEKS = pd.date_range(START, END, freq="W-MON", inclusive="left")
TRAIN_WEEKS = WEEKS[WEEKS < TRAIN_END]
MIN_ACTIVE_WEEKS = 45  # ceil(0.90 * 49)
MAX_CATEGORIES = 10


def validate_weekly_items(weekly: pd.DataFrame) -> pd.DataFrame:
    """Validate sparse, positive counts at category × Monday grain."""
    columns = ["week_start", "category", "item_count"]
    if not set(columns).issubset(weekly.columns) or weekly.empty:
        raise ValueError("Expected nonempty weekly item counts with required columns.")
    frame = weekly.loc[:, columns].copy()
    dates = pd.to_datetime(frame["week_start"], errors="raise")
    if dates.isna().any() or not dates.isin(WEEKS).all():
        raise ValueError("Every week must be a Monday in the observation window.")
    frame["week_start"] = dates
    if not frame["category"].map(
        lambda value: isinstance(value, str) and bool(value.strip())
    ).all():
        raise ValueError("Category must be a nonempty string.")
    counts = pd.to_numeric(frame["item_count"], errors="raise")
    if (
        counts.isna().any()
        or not np.isfinite(counts).all()
        or (counts <= 0).any()
        or (counts % 1 != 0).any()
    ):
        raise ValueError("Sparse source counts must be positive integers.")
    frame["item_count"] = counts.astype("int64")
    if frame.duplicated(["week_start", "category"]).any():
        raise ValueError("Duplicate category-week in source.")
    return frame


def training_category_profile(weekly: pd.DataFrame) -> pd.DataFrame:
    """Rank and select named categories using the initial training window only."""
    frame = validate_weekly_items(weekly)
    train = frame.loc[frame["week_start"] < TRAIN_END]
    if train.empty:
        raise ValueError("No training observations.")
    profile = (
        train.groupby("category", as_index=False)
        .agg(total_train_items=("item_count", "sum"),
             active_train_weeks=("week_start", "nunique"))
        .sort_values(
            ["total_train_items", "category"], ascending=[False, True]
        )
        .reset_index(drop=True)
    )
    profile["train_coverage_pct"] = (
        100 * profile["active_train_weeks"] / len(TRAIN_WEEKS)
    )
    profile["eligible"] = (
        (profile["category"] != "Unknown")
        & (profile["active_train_weeks"] >= MIN_ACTIVE_WEEKS)
    )
    profile["selected"] = False
    profile.loc[profile.index[profile["eligible"]][:MAX_CATEGORIES], "selected"] = True
    return profile


def build_weekly_panel(weekly: pd.DataFrame) -> pd.DataFrame:
    """Complete the fixed category-week grid and assign chronological partitions.

    Caller must first establish the observation window and source coverage.
    Missing category-week rows mean zero recorded items, not zero demand.
    """
    frame = validate_weekly_items(weekly)
    profile = training_category_profile(frame)
    categories = profile.loc[profile["selected"], "category"].tolist()
    if not categories:
        raise ValueError("No categories meet the training-only eligibility rules.")

    grid = pd.MultiIndex.from_product(
        [WEEKS, categories], names=["week_start", "category"]
    )
    observed = frame.set_index(["week_start", "category"])["item_count"]
    panel = observed.reindex(grid, fill_value=0).rename("item_count").reset_index()
    panel["split"] = "test"
    panel.loc[panel["week_start"] < VALIDATION_END, "split"] = "validation"
    panel.loc[panel["week_start"] < TRAIN_END, "split"] = "train"
    return panel

"""Validate one sparse source week before constructing dense model input."""

from collections.abc import Iterable
from datetime import date, timedelta
from numbers import Integral

import pandas as pd

from forecasting_final import SELECTED_CATEGORIES

SOURCE_COLUMNS = ("week_start", "category", "item_count")


def validate_source_week(
    weekly: pd.DataFrame,
    *,
    source_week: date,
    coverage_dates: Iterable[date],
    expected_total: int,
) -> pd.Series:
    """Reconcile all categories, then return the frozen dense integer vector.

    Dates and counts are native database types, not raw CSV text. The caller
    establishes a consistent DB snapshot and verifies the source interval
    has elapsed. Coverage is a historical sanity check, not an ETL watermark.
    """
    if type(source_week) is not date or source_week.weekday() != 0:
        raise ValueError("Source week must be a Monday calendar date.")
    if (
        isinstance(expected_total, bool)
        or not isinstance(expected_total, Integral)
        or expected_total < 0
    ):
        raise ValueError("Expected total must be a nonnegative integer.")

    if not isinstance(weekly, pd.DataFrame):
        raise TypeError("Expected a pandas DataFrame.")
    if (
        weekly.empty
        or not weekly.columns.is_unique
        or not set(SOURCE_COLUMNS).issubset(weekly.columns)
    ):
        raise ValueError("Expected nonempty source rows with required unique columns.")

    observed: dict[str, int] = {}
    for week, category, count in weekly.loc[:, list(SOURCE_COLUMNS)].itertuples(
        index=False, name=None
    ):
        if type(week) is not date or week != source_week:
            raise ValueError("Every row must belong to the requested source week.")
        if not isinstance(category, str) or not category.strip():
            raise ValueError("Category must be a nonempty string.")
        if category in observed:
            raise ValueError("Duplicate category-week in source.")
        if isinstance(count, bool) or not isinstance(count, Integral) or count <= 0:
            raise ValueError("Sparse source counts must be positive integers.")
        observed[category] = int(count)

    days = list(coverage_dates)
    expected_days = {source_week + timedelta(days=i) for i in range(7)}
    if any(type(day) is not date for day in days) or set(days) != expected_days:
        raise ValueError("Source coverage must include exactly the seven requested dates.")

    if sum(observed.values()) != expected_total:
        raise ValueError("Source item-count reconciliation failed.")

    return pd.Series(
        [observed.get(category, 0) for category in SELECTED_CATEGORIES],
        index=list(SELECTED_CATEGORIES),
        name="item_count",
    )

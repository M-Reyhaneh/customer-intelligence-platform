"""Pure inference for the frozen one-week-ahead naive forecast."""

from datetime import date
from numbers import Integral

import pandas as pd

from forecasting_final import SELECTED_CATEGORIES

FORECAST_COLUMNS = ("forecast_week", "source_week", "category", "prediction", "model")


def predict_next_week(
    counts: pd.Series, *, source_week: date, forecast_week: date
) -> pd.DataFrame:
    """Return a forecast from verified previous-week counts indexed by category.

    The caller verifies source coverage, reconciliation and week completion.
    This function checks its own dense input contract and performs no I/O.
    """
    if type(source_week) is not date or type(forecast_week) is not date:
        raise ValueError("Source and forecast weeks must be calendar dates.")
    if (
        source_week.weekday() != 0
        or forecast_week.weekday() != 0
        or (forecast_week - source_week).days != 7
    ):
        raise ValueError("Source and forecast must be consecutive Monday-start weeks.")

    if not isinstance(counts, pd.Series):
        raise TypeError("Expected a pandas Series indexed by category.")
    if not counts.index.is_unique:
        raise ValueError("Duplicate categories in predictor input.")
    if set(counts.index) != set(SELECTED_CATEGORIES):
        raise ValueError("Expected exactly the frozen category scope.")

    predictions = []
    for category in SELECTED_CATEGORIES:
        value = counts.loc[category]
        if isinstance(value, bool) or not isinstance(value, Integral) or value < 0:
            raise ValueError("Expected nonnegative integer counts.")
        predictions.append(int(value))

    return pd.DataFrame({
        "forecast_week": forecast_week.isoformat(),
        "source_week": source_week.isoformat(),
        "category": list(SELECTED_CATEGORIES),
        "prediction": predictions,
        "model": "naive",
    }, columns=FORECAST_COLUMNS)

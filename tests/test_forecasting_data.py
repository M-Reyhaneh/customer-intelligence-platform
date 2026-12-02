"""Regression tests for the weekly panel and training-only category selection."""

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from forecasting_data import (
    END,
    MAX_CATEGORIES,
    START,
    TRAIN_END,
    TRAIN_WEEKS,
    VALIDATION_END,
    WEEKS,
    build_weekly_panel,
    training_category_profile,
)


def rows(category, weeks, count):
    return pd.DataFrame(
        {"week_start": weeks, "category": category, "item_count": count}
    )


def test_calendar_boundaries():
    assert len(WEEKS) == 81
    assert len(TRAIN_WEEKS) == 49
    assert sum((WEEKS >= TRAIN_END) & (WEEKS < VALIDATION_END)) == 16
    assert sum(WEEKS >= VALIDATION_END) == 16


def test_future_counts_do_not_change_category_selection():
    train = pd.concat(
        [rows("A", TRAIN_WEEKS, 10), rows("B", TRAIN_WEEKS, 20)],
        ignore_index=True,
    )
    future = WEEKS[WEEKS >= TRAIN_END]
    changed = pd.concat(
        [train, rows("A", future, 100000), rows("Future only", future, 999999)],
        ignore_index=True,
    )
    assert_frame_equal(
        training_category_profile(train), training_category_profile(changed)
    )
    assert_frame_equal(
        build_weekly_panel(train).query("split == 'train'").reset_index(drop=True),
        build_weekly_panel(changed).query("split == 'train'").reset_index(drop=True),
    )


def test_coverage_unknown_and_deterministic_top_ten():
    weekly = pd.concat(
        [rows(f"C{i:02}", TRAIN_WEEKS[:45], 10) for i in range(12)]
        + [rows("Sparse", TRAIN_WEEKS[:44], 999),
           rows("Unknown", TRAIN_WEEKS, 999)],
        ignore_index=True,
    )
    profile = training_category_profile(weekly.sample(frac=1, random_state=42))
    selected = profile.loc[profile["selected"], "category"].tolist()
    assert selected == [f"C{i:02}" for i in range(MAX_CATEGORIES)]
    eligible = profile.set_index("category")["eligible"]
    assert not eligible["Sparse"]
    assert not eligible["Unknown"]


def test_panel_completes_grid_and_keeps_fixed_splits():
    weekly = pd.concat(
        [rows("A", TRAIN_WEEKS[:45], 7), rows("B", TRAIN_WEEKS, 3),
         rows("Future only", WEEKS[-2:], 100)],
        ignore_index=True,
    )
    panel = build_weekly_panel(weekly)
    assert len(panel) == 81 * 2
    assert not panel.duplicated(["week_start", "category"]).any()
    assert panel.groupby("split").size().to_dict() == {
        "train": 98, "validation": 32, "test": 32
    }
    assert set(panel["category"]) == {"A", "B"}
    assert panel["item_count"].sum() == 45 * 7 + 49 * 3
    assert panel.loc[panel["week_start"] == WEEKS[-1], "item_count"].eq(0).all()


@pytest.mark.parametrize("week", [START - pd.Timedelta(days=7),
                                  START + pd.Timedelta(days=1), END])
def test_rejects_invalid_weeks(week):
    with pytest.raises(ValueError, match="Monday"):
        build_weekly_panel(rows("A", [week], 5))


@pytest.mark.parametrize("count", [0, -1, 1.5, float("nan"), float("inf")])
def test_rejects_invalid_counts(count):
    with pytest.raises(ValueError, match="positive integers"):
        build_weekly_panel(rows("A", [START], count))


def test_rejects_duplicate_category_week():
    weekly = rows("A", [START, START], 5)
    with pytest.raises(ValueError, match="Duplicate"):
        build_weekly_panel(weekly)


def test_no_eligible_categories():
    with pytest.raises(ValueError, match="No categories"):
        build_weekly_panel(rows("A", TRAIN_WEEKS[:44], 5))

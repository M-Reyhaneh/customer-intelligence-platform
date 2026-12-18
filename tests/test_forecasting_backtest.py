"""Development-only comparison and artifact checks on synthetic counts."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

mlflow = pytest.importorskip("mlflow")
pytest.importorskip("lightgbm")
pytest.importorskip("xgboost")
pytest.importorskip("optuna")

from forecasting_backtest import execute, settings, verify
from forecasting_baselines import DEVELOPMENT_WEEKS, VALIDATION_WEEKS
from forecasting_candidates import (
    COMMON,
    FAMILIES,
    INNER,
    SEASONAL,
    baselines,
    compare,
    folds,
    panels,
    predict,
)
from forecasting_data import TRAIN_END, VALIDATION_END
from forecasting_final import SELECTED_CATEGORIES
from forecasting_ml import walk_forward_ml


def data():
    return pd.DataFrame(
        [
            (week, cat, (i % 13 + 1) * (j + 1))
            for i, week in enumerate(DEVELOPMENT_WEEKS)
            for j, cat in enumerate(SELECTED_CATEGORIES)
        ],
        columns=["week_start", "category", "item_count"],
    )


def test_calendar_and_matched_denominators():
    _, history = panels(data())
    rows = baselines(history)
    seasonal = rows[rows.model == SEASONAL]
    assert len(COMMON) == 13
    assert seasonal.week_start.min() == VALIDATION_WEEKS[3]
    for row in seasonal.itertuples():
        assert (
            row.prediction
            == history.at[row.week_start - pd.Timedelta(weeks=52), row.category]
        )
    full, common = compare(rows, ["naive", SEASONAL])
    assert full.n.tolist() == [160]
    assert common.n.tolist() == [130, 130]
    with pytest.raises(ValueError, match="missing forecast"):
        compare(rows.iloc[:-1], ["naive", SEASONAL])
    rows.loc[rows.model == SEASONAL, "actual"] += 1
    with pytest.raises(ValueError, match="Misaligned"):
        compare(rows, ["naive", SEASONAL])


def test_search_scope_and_holdout():
    frame = data()
    inner, _ = panels(frame)
    frame.loc[frame.week_start >= TRAIN_END, "item_count"] += 100000
    pd.testing.assert_frame_equal(panels(frame)[0], inner)
    frame.loc[frame.week_start >= INNER[0], "item_count"] += 123
    assert panels(frame)[0].columns.equals(inner.columns)
    frame.loc[0, "week_start"] = VALIDATION_END
    with pytest.raises(ValueError, match="Test observations"):
        panels(frame)


@pytest.mark.parametrize("family", FAMILIES)
def test_origin_causality_and_replay(family):
    _, history = panels(data())
    later = history.copy()
    later.loc[VALIDATION_WEEKS[0] :] += 50000

    def first(panel):
        return predict(folds(panel, VALIDATION_WEEKS)[:1], family, 42, {}, family)[0]

    original = first(history)
    np.testing.assert_allclose(original.prediction, first(later).prediction)
    if family.startswith("global"):
        old = walk_forward_ml(history)
        old = old[(old.week_start == VALIDATION_WEEKS[0]) & (old.model == family)]
        np.testing.assert_allclose(original.prediction, old.prediction)


def test_trial_limits():
    path = Path(__file__).resolve().parents[1] / "backtest.toml"
    assert settings(path, 0)["trials_per_family"] == 0
    with pytest.raises(ValueError):
        settings(path, 51)


def test_nested_search_and_readback(tmp_path, monkeypatch):
    uri = "sqlite:///" + (tmp_path / "runs.db").as_posix()
    previous = mlflow.get_tracking_uri()
    monkeypatch.chdir(tmp_path)
    try:
        mlflow.set_tracking_uri(uri)
        client = mlflow.MlflowClient()
        experiment = client.create_experiment(
            "bounded", artifact_location=(tmp_path / "store").as_uri()
        )
        cfg = {"experiment": "bounded", "trials_per_family": 1, "seed": 42}
        run_id = execute(tmp_path, data(), "synthetic", cfg)
        verify(run_id)
        runs = client.search_runs([experiment])
        assert len(runs) == 15
        assert all(r.info.status == "FINISHED" for r in runs)
        children = [r for r in runs if r.data.tags.get("mlflow.parentRunId") == run_id]
        assert len(children) == 14
        trials = [r for r in children if r.data.tags["phase"] == "inner_search"]
        assert len(trials) == 4
        assert all("inner_MAE" in r.data.metrics for r in trials)
        seasonal = next(r for r in children if r.info.run_name == SEASONAL)
        assert "full_MAE" not in seasonal.data.metrics
        assert seasonal.data.metrics["common_n"] == 130
        for metric in ("MAE", "RMSE", "MASE", "WAPE_pct", "bias"):
            history = client.get_metric_history(
                seasonal.info.run_id, "weekly_" + metric
            )
            assert sorted(point.step for point in history) == list(range(3, 16))
        files = {f.path for f in client.list_artifacts(seasonal.info.run_id)}
        assert files == {"predictions.csv", "weekly.csv", "categories.csv"}
        client.log_metric(seasonal.info.run_id, "common_MAE", 999999, step=2)
        with pytest.raises(ValueError, match="metric mismatch"):
            verify(run_id)
    finally:
        mlflow.set_tracking_uri(previous)

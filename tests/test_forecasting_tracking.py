"""Exercise validation replay without Olist or a network service."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest

mlflow = pytest.importorskip("mlflow")

from forecasting_baselines import DEVELOPMENT_WEEKS, VALIDATION_WEEKS, forecast_metrics
from forecasting_data import START, VALIDATION_END
from forecasting_final import SELECTED_CATEGORIES
from forecasting_tracking import evaluate, extract, track

MODELS = ["naive", "global_ridge", "global_tree"]


def synthetic():
    return pd.DataFrame(
        [
            (week, cat, (i % 11) + j + 1)
            for i, week in enumerate(DEVELOPMENT_WEEKS)
            for j, cat in enumerate(SELECTED_CATEGORIES)
        ],
        columns=["week_start", "category", "item_count"],
    )


def test_no_holdout():
    frame = synthetic()
    frame.loc[0, "week_start"] = VALIDATION_END
    with pytest.raises(ValueError, match="Test observations"):
        evaluate(frame, MODELS)


def test_snapshot(tmp_path, monkeypatch):
    conn = MagicMock()
    monkeypatch.setattr("forecasting_tracking.psycopg.connect", lambda **kw: conn)
    for key in ("DB_NAME", "DB_HOST", "DB_USER", "DB_PASSWORD", "DB_PORT"):
        monkeypatch.setenv(key, "1234")
    (tmp_path / ".env").touch()
    session = conn.__enter__.return_value
    cursor = session.cursor.return_value.__enter__.return_value
    data = synthetic()
    cursor.description = [SimpleNamespace(name=c) for c in data]
    totals = [
        (w.date(), n) for w, n in data.groupby("week_start").item_count.sum().items()
    ]
    rows = list(data.itertuples(index=False, name=None))
    cursor.fetchall.side_effect = [rows, totals, rows, totals[:-1]]
    assert len(extract(tmp_path, "weekly")) == len(rows)
    assert session.read_only
    assert cursor.execute.call_count == 2
    for call in cursor.execute.call_args_list:
        assert call.args[1] == (START.date(), VALIDATION_END.date())
    with pytest.raises(ValueError, match="unreconciled"):
        extract(tmp_path, "weekly")


def test_saved_runs(tmp_path):
    old = mlflow.get_tracking_uri()
    try:
        mlflow.set_tracking_uri("sqlite:///" + (tmp_path / "test.db").as_posix())
        client = mlflow.MlflowClient()
        experiment = client.create_experiment(
            "test", artifact_location=(tmp_path / "artifacts").as_uri()
        )
        config = {"experiment": "test", "models": MODELS}
        table = track(tmp_path, synthetic(), "query", config)
        runs = client.search_runs([experiment])
        assert len(runs) == 3
        assert len({run.data.tags["comparison_id"] for run in runs}) == 1
        assert {r.data.params["model"] for r in runs} == set(MODELS)
        for run in runs:
            assert run.info.status == "FINISHED"
            rid = run.info.run_id
            assert {f.path for f in client.list_artifacts(rid)} == {
                "predictions.csv",
                "weekly.csv",
                "categories.csv",
                "comparison.csv",
                "configuration.json",
                "environment.json",
            }
            weekly = client.get_metric_history(rid, "weekly_MAE")
            assert sorted(m.step for m in weekly) == list(range(len(VALIDATION_WEEKS)))
            rows = pd.read_csv(client.download_artifacts(rid, "predictions.csv"))
            assert len(rows) == 160
            score = forecast_metrics(rows)["MAE"]
            assert score == pytest.approx(run.data.metrics["MAE"])
            assert score == pytest.approx(
                table.set_index("model").at[run.data.params["model"], "MAE"]
            )
    finally:
        mlflow.set_tracking_uri(old)


def test_weekly_metrics_skip_undefined_values_and_preserve_calendar(
    tmp_path, monkeypatch
):
    from forecasting_tracking import log_validation_outputs

    rows = pd.DataFrame(
        {
            "week_start": [VALIDATION_WEEKS[5], VALIDATION_WEEKS[2]],
            "category": ["a", "a"],
            "actual": [0.0, 4.0],
            "prediction": [3.0, 2.0],
            "mase_scale": [0.0, 0.0],
        }
    )
    logged = {}
    monkeypatch.setattr(
        mlflow, "log_metrics", lambda values, step: logged.update({step: values})
    )
    log_validation_outputs(rows, tmp_path)
    assert set(logged) == {2, 5}
    assert logged[2]["weekly_WAPE_pct"] == 50
    assert "weekly_WAPE_pct" not in logged[5]
    assert all("weekly_MASE" not in entry for entry in logged.values())
    assert logged[5]["weekly_bias"] == 3

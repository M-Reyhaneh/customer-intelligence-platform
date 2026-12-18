"""Replay the fixed Olist validation protocol and log comparable local runs."""

import platform
import tomllib
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import mlflow
import numpy as np
import pandas as pd
import psycopg

from forecasting_artifacts import (
    DECISION_COMMIT,
    RUNTIME_PACKAGES,
    csv_bytes,
    git_provenance,
    input_sha256,
    sha256,
)
from forecasting_baselines import (
    DEVELOPMENT_WEEKS,
    VALIDATION_WEEKS,
    development_history,
    forecast_metrics,
    metric_table,
    walk_forward_baselines,
)
from forecasting_config import load_db_config
from forecasting_data import START, TRAIN_END, VALIDATION_END, validate_weekly_items
from forecasting_db import DatabaseExtractionError
from forecasting_final import SELECTED_CATEGORIES
from forecasting_ml import FEATURES, ML_MODELS, make_model, walk_forward_ml

SERVER = "http://127.0.0.1:5000"
SQL_PATH = "sql/27_forecasting_weekly_items.sql"
TOTALS = """
SELECT date_trunc('week', order_purchase_date)::date, count(*)
FROM analytics.fact_order_items
WHERE order_purchase_date >= %s AND order_purchase_date < %s
GROUP BY 1 ORDER BY 1
"""


def extract(root, sql):
    config = load_db_config(root / ".env")
    bounds = (START.date(), VALIDATION_END.date())
    try:
        with psycopg.connect(
            host=config.host,
            port=config.port,
            dbname=config.dbname,
            user=config.user,
            password=config.password,
            connect_timeout=10,
        ) as conn:
            conn.read_only = True
            conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            with conn.cursor() as cur:
                cur.execute(sql, bounds)
                weekly = pd.DataFrame(
                    cur.fetchall(), columns=[c.name for c in cur.description]
                )
                cur.execute(TOTALS, bounds)
                totals = dict(cur.fetchall())
    except psycopg.Error:
        raise DatabaseExtractionError("Development extraction failed.") from None
    frame = validate_weekly_items(weekly)
    observed = frame.groupby("week_start")["item_count"].sum()
    if (
        set(totals) != set(DEVELOPMENT_WEEKS.date)
        or {week.date(): count for week, count in observed.items()} != totals
    ):
        raise ValueError("Incomplete or unreconciled development weeks.")
    return frame


def evaluate(weekly, models):
    if len(models) != 3 or set(models) != {"naive", *ML_MODELS}:
        raise ValueError("Expected the fixed naive, Ridge and tree comparison.")
    history = development_history(weekly)
    if set(history.columns) != set(SELECTED_CATEGORIES):
        raise ValueError("Category scope differs from the frozen decision.")
    naive = walk_forward_baselines(history).query("model == 'naive'")
    predictions = pd.concat([naive, walk_forward_ml(history)], ignore_index=True)
    expected = pd.MultiIndex.from_product(
        [models, VALIDATION_WEEKS, SELECTED_CATEGORIES]
    )
    keys = pd.MultiIndex.from_frame(predictions[["model", "week_start", "category"]])
    if (
        not keys.is_unique
        or len(keys) != len(expected)
        or not keys.isin(expected).all()
    ):
        raise ValueError("Incomplete or duplicate validation predictions.")
    return predictions


def runtime_environment(*extra_packages):
    packages = (*RUNTIME_PACKAGES, "mlflow", *extra_packages)
    return {
        **{name: version(name) for name in packages},
        "python": platform.python_version(),
    }


def write_csv(path, frame):
    content = csv_bytes(frame)
    path.write_bytes(content)
    return sha256(content)


def log_validation_outputs(rows, directory):
    """Log weekly scores on the original calendar and stage the three shared CSVs."""
    weekly = metric_table(rows, by=("week_start",))
    for _, row in weekly.iterrows():
        # A 52-week lag first becomes available at step 3, not step 0.
        step = int(VALIDATION_WEEKS.get_loc(row.week_start))
        mlflow.log_metrics(
            {
                "weekly_" + key: float(row[key])
                for key in ("MAE", "RMSE", "WAPE_pct", "MASE", "bias")
                if np.isfinite(row[key])
            },
            step=step,
        )
    write_csv(directory / "weekly.csv", weekly)
    write_csv(directory / "categories.csv", metric_table(rows, by=("category",)))
    return write_csv(directory / "predictions.csv", rows)


def track(root, weekly, sql, config):
    predictions = evaluate(weekly, config["models"])
    table = metric_table(predictions)
    reference = table.set_index("model").at["naive", "MAE"]
    table["MAE_minus_naive"] = table["MAE"] - reference
    revision, dirty = git_provenance(root)
    batch = uuid4().hex
    tags = {
        "comparison_id": batch,
        "input_sha256": input_sha256(weekly),
        "code_revision": revision,
        "dirty_tree": str(dirty),
        "decision_commit": DECISION_COMMIT,
        "sql_sha256": sha256(sql.encode()),
        "purpose": "validation_replay",
        "tracking_script_sha256": sha256(Path(__file__).read_bytes()),
    }
    environment = runtime_environment()
    mlflow.set_experiment(config["experiment"])
    for model in config["models"]:
        rows = predictions.loc[predictions.model == model].dropna(axis=1, how="all")
        metrics = forecast_metrics(rows)
        metrics["MAE_minus_naive"] = metrics["MAE"] - reference
        params = {
            "model": model,
            "target": "item_count",
            "grain": "category_week",
            "horizon_weeks": 1,
            "train_start": START.date(),
            "validation_start": TRAIN_END.date(),
            "validation_end_exclusive": VALIDATION_END.date(),
            "split": "expanding_validation",
        }
        if model in ML_MODELS:
            pipeline = make_model(model)
            params.update(pipeline.named_steps["regressor"].get_params())
            params["features"] = ",".join(FEATURES)
            params["numeric_preprocessing"] = str(
                pipeline.named_steps["preprocessing"].transformers[0][1]
            )
        else:
            params["features"] = "lag_1"
        with mlflow.start_run(run_name=model, tags=tags) as run:
            mlflow.log_params(params)
            mlflow.log_metrics({k: v for k, v in metrics.items() if np.isfinite(v)})
            mlflow.log_dict(environment, "environment.json")
            mlflow.log_dict(config, "configuration.json")
            with TemporaryDirectory() as directory:
                path = Path(directory)
                log_validation_outputs(rows, path)
                write_csv(path / "comparison.csv", table)
                mlflow.log_artifacts(directory)
            run_id = run.info.run_id
        print(model, run_id, "MAE", metrics["MAE"])
    print("Comparison:", batch)
    if not np.isclose(reference, 18.1875, atol=1e-9, rtol=0):
        print(
            "WARNING: naive MAE differs from the historical 18.1875. Check data and code."
        )
    return table


def main():
    root = Path.cwd()
    config = tomllib.loads((root / "tracking.toml").read_text(encoding="utf-8"))
    sql = (root / SQL_PATH).read_text(encoding="utf-8")
    mlflow.set_tracking_uri(SERVER)
    mlflow.MlflowClient().search_experiments(max_results=1)
    track(root, extract(root, sql), sql, config)


if __name__ == "__main__":
    main()

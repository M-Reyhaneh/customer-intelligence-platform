"""Local, validation-only Olist model comparison with Optuna and MLflow."""

import argparse
import json
import platform
import tomllib
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import mlflow
import numpy as np
import optuna
import pandas as pd
import xgboost
from matplotlib.figure import Figure

from forecasting_artifacts import (
    DECISION_COMMIT,
    RUNTIME_PACKAGES,
    csv_bytes,
    git_provenance,
    input_sha256,
    sha256,
)
from forecasting_baselines import VALIDATION_WEEKS, forecast_metrics, metric_table
from forecasting_candidates import (
    COMMON,
    FAMILIES,
    INNER,
    SEASONAL,
    baselines,
    compare,
    folds,
    panels,
    pipeline_for,
    predict,
    suggest,
)
from forecasting_data import TRAIN_END, VALIDATION_END, validate_weekly_items
from forecasting_ml import FEATURES
from forecasting_tracking import SQL_PATH, extract

SERVER = "http://127.0.0.1:5000"


def settings(path, trials):
    config = tomllib.loads(path.read_text(encoding="utf-8"))
    if trials is not None:
        config["trials_per_family"] = trials
    if (
        set(config) != {"experiment", "trials_per_family", "seed"}
        or not isinstance(config["experiment"], str)
        or not config["experiment"].strip()
        or type(config["trials_per_family"]) is not int
        or not 0 <= config["trials_per_family"] <= 50
        or type(config["seed"]) is not int
        or not 0 <= config["seed"] < 2**32
    ):
        raise ValueError("Expected experiment, seed and 0..50 trials_per_family")
    return config


def tune(family, splits, seed, budget):
    sampler = optuna.samplers.TPESampler(seed=seed, n_startup_trials=4)
    study = optuna.create_study(direction="minimize", sampler=sampler)

    def objective(trial):
        params = suggest(trial, family)
        with mlflow.start_run(
            run_name=f"{family}-trial-{trial.number}",
            nested=True,
            tags={"phase": "inner_search", "family": family},
        ) as run:
            trial.set_user_attr("run_id", run.info.run_id)
            mlflow.log_params(params)
            rows, _ = predict(splits, family, seed, params, family)
            errors = metric_table(rows, by=("week_start",))
            for step, score in enumerate(errors.MAE):
                mlflow.log_metric("inner_weekly_MAE", float(score), step=step)
            value = forecast_metrics(rows)["MAE"]
            mlflow.log_metric("inner_MAE", value)
            return value

    study.optimize(objective, n_trials=budget, n_jobs=1)
    best = study.best_trial
    return {
        "params": best.params,
        "inner_MAE": best.value,
        "run_id": best.user_attrs["run_id"],
    }


def write_csv(path, frame):
    path.write_bytes(csv_bytes(frame))
    return sha256(path.read_bytes())


def log_model(name, rows, full, common, params, selected, importance):
    tags = {"phase": "outer_validation", "model": name}
    if selected:
        tags["selected_trial_run_id"] = selected["run_id"]
    with mlflow.start_run(run_name=name, nested=True, tags=tags) as run:
        mlflow.log_params({k: str(v) for k, v in params.items() if v is not None})
        for prefix, table in [("full_", full), ("common_", common)]:
            if name in table.model.values:
                scores = table.set_index("model").loc[name]
                mlflow.log_metrics(
                    {prefix + k: float(v) for k, v in scores.items() if np.isfinite(v)}
                )
        weekly = metric_table(rows, by=("week_start",))
        for _, row in weekly.iterrows():
            mlflow.log_metrics(
                {
                    "weekly_" + k: float(row[k])
                    for k in ("MAE", "WAPE_pct", "bias", "RMSE", "MASE")
                    if np.isfinite(row[k])
                },
                step=int(VALIDATION_WEEKS.get_loc(row.week_start)),
            )
        with TemporaryDirectory() as temp:
            path = Path(temp)
            digest = write_csv(path / "predictions.csv", rows)
            write_csv(path / "weekly.csv", weekly)
            write_csv(path / "categories.csv", metric_table(rows, by=("category",)))
            if not importance.empty:
                data = importance.copy()
                data.insert(0, "week_start", VALIDATION_WEEKS)
                write_csv(path / "feature_importance_by_fit.csv", data)
            mlflow.log_artifacts(temp)
        mlflow.set_tag("prediction_sha256", digest)
        return {"run_id": run.info.run_id, "sha256": digest}


def plot_errors(rows, path):
    fig = Figure(figsize=(11, 6), layout="constrained")
    ax = fig.subplots()
    errors = metric_table(rows, by=("model", "week_start"))
    for name, data in errors.groupby("model"):
        ax.plot(
            data.week_start,
            data.MAE,
            label=name,
            linewidth=2 if name == "naive" else 1.1,
        )
    ax.legend(fontsize=8, bbox_to_anchor=(1.01, 1), loc="upper left")
    ax.set(
        title="Weekly validation errors",
        xlabel="Target week",
        ylabel="MAE (order items)",
    )
    ax.tick_params(axis="x", rotation=30)
    fig.savefig(path, dpi=130)


def execute(root, weekly, sql, config):
    weekly = validate_weekly_items(weekly)
    inner, outer = panels(weekly)
    seed, budget = config["seed"], config["trials_per_family"]
    revision, dirty = git_provenance(root)
    tags = {
        "purpose": "exploratory_validation",
        "input_sha256": input_sha256(weekly),
        "code_revision": revision,
        "dirty_tree": str(dirty),
        "decision_commit": DECISION_COMMIT,
        "sql_sha256": sha256(sql.encode()),
    }
    mlflow.set_experiment(config["experiment"])
    with mlflow.start_run(run_name="walk-forward", tags=tags) as parent:
        run_id = parent.info.run_id
        mlflow.log_params(
            {
                **config,
                "horizon_weeks": 1,
                "validation_start": TRAIN_END.date(),
                "end_exclusive": VALIDATION_END.date(),
                "inner_start": INNER[0].date(),
                "common_start": COMMON[0].date(),
                "seasonal_lag": 52,
                "selection_metric": "inner_MAE",
            }
        )
        packages = {
            p: version(p) for p in (*RUNTIME_PACKAGES, "mlflow", "optuna", "lightgbm")
        }
        mlflow.log_dict(
            {
                **packages,
                "python": platform.python_version(),
                "xgboost": xgboost.__version__,
            },
            "environment.json",
        )
        mlflow.log_dict(
            {
                **config,
                "features": list(FEATURES),
                "inner_categories": list(inner.columns),
                "validation_categories": list(outer.columns),
                "inner_weeks": list(INNER.strftime("%Y-%m-%d")),
                "validation_weeks": list(VALIDATION_WEEKS.strftime("%Y-%m-%d")),
                "source_hashes": {
                    p.name: sha256(p.read_bytes())
                    for p in Path(__file__).parent.glob("forecasting_*.py")
                },
            },
            "protocol.json",
        )
        choices = {}
        if budget:
            search = folds(inner, INNER)
            for family in FAMILIES:
                print(f"Tuning {family}: {budget} trials", flush=True)
                choices[family] = tune(family, search, seed, budget)
            mlflow.log_dict(choices, "selected_trials.json")
        validation = folds(outer, VALIDATION_WEEKS)
        frames = [baselines(outer)]
        details = {
            "naive": ({"lag": 1}, None, pd.DataFrame()),
            SEASONAL: ({"lag": 52}, None, pd.DataFrame()),
        }
        for family in FAMILIES:
            for choice in [None, choices[family]] if budget else [None]:
                name = family + ("_tuned" if choice else "")
                params = choice["params"] if choice else {}
                rows, importance = predict(validation, family, seed, params, name)
                frames.append(rows)
                actual = (
                    pipeline_for(family, seed, params)
                    .named_steps["regressor"]
                    .get_params()
                )
                details[name] = (actual, choice, importance)
        rows = pd.concat(frames, ignore_index=True).drop(columns=["history_weeks"])
        rows["error"] = rows.prediction - rows.actual
        full, common = compare(rows, details)
        children = {}
        for name, info in details.items():
            subset = rows[rows.model == name].sort_values(["week_start", "category"])
            children[name] = log_model(name, subset, full, common, *info)
        with TemporaryDirectory() as temp:
            path = Path(temp)
            write_csv(path / "full_16.csv", full)
            write_csv(path / "common_13.csv", common)
            plot_errors(rows, path / "weekly_mae.png")
            mlflow.log_artifacts(temp)
        mlflow.log_dict(children, "manifest.json")
        baseline = full.set_index("model").at["naive", "MAE"]
        if not np.isclose(baseline, 18.1875, rtol=0, atol=1e-9):
            print(
                "WARNING: naive validation MAE differs from 18.1875. Check data and code."
            )
        print("Parent run:", run_id)
        for label, table in [
            ("Full validation (16 weeks)", full),
            ("Matched weeks (13 weeks)", common),
        ]:
            print(label)
            print(
                table[["model", "n", "MAE", "MAE_minus_naive", "WAPE_pct"]].to_string(
                    index=False
                )
            )
    return run_id


def verify(run_id):
    """Read back logged artifacts and recompute both tables without the database."""
    client = mlflow.MlflowClient()
    parent = client.get_run(run_id)
    if (
        parent.info.status != "FINISHED"
        or parent.data.tags.get("purpose") != "exploratory_validation"
    ):
        raise ValueError("Expected a completed backtest parent")
    models = {"naive", SEASONAL, *FAMILIES}
    if int(parent.data.params["trials_per_family"]):
        models.update(f + "_tuned" for f in FAMILIES)
    with TemporaryDirectory() as temp:
        folders = {}

        def read(rid, name):
            folder = folders.setdefault(rid, Path(temp) / str(len(folders)))
            folder.mkdir(exist_ok=True)
            return Path(client.download_artifacts(rid, name, str(folder)))

        manifest = json.loads(read(run_id, "manifest.json").read_text(encoding="utf-8"))
        if set(manifest) != models:
            raise ValueError("Incomplete model manifest")
        frames = []
        for name, info in manifest.items():
            run = client.get_run(info["run_id"])
            if (
                run.info.status != "FINISHED"
                or run.data.tags.get("mlflow.parentRunId") != run_id
            ):
                raise ValueError("Invalid child run")
            path = read(run.info.run_id, "predictions.csv")
            if sha256(path.read_bytes()) != info["sha256"]:
                raise ValueError("Prediction checksum mismatch")
            frame = pd.read_csv(path, parse_dates=["week_start"])
            if not np.allclose(
                frame.error, frame.prediction - frame.actual, atol=1e-9, rtol=1e-9
            ):
                raise ValueError("Incorrect residual")
            if not frame.model.eq(name).all():
                raise ValueError("Incorrect model")
            frames.append(frame)
        tables = compare(pd.concat(frames, ignore_index=True), models)
        for file, prefix, table in zip(
            ("full_16.csv", "common_13.csv"), ("full_", "common_"), tables, strict=True
        ):
            saved = (
                pd.read_csv(read(run_id, file))
                .sort_values("model")
                .reset_index(drop=True)
            )
            expected = table.sort_values("model").reset_index(drop=True)
            pd.testing.assert_frame_equal(
                saved, expected, check_dtype=False, rtol=1e-9, atol=1e-9
            )
            for name, scores in expected.set_index("model").iterrows():
                logged = client.get_run(manifest[name]["run_id"]).data.metrics
                for k, v in scores.items():
                    if np.isfinite(v) and not np.isclose(
                        logged[prefix + k], v, rtol=1e-9, atol=1e-9
                    ):
                        raise ValueError("Logged metric mismatch")
    print("Verified predictions, both comparison tables and aggregate metrics:", run_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--trials",
        type=int,
        help="Optuna trials per family (0 disables tuning, maximum 50)",
    )
    group.add_argument(
        "--verify",
        metavar="PARENT_RUN_ID",
        help="Verify a previous run without fitting",
    )
    args = parser.parse_args()
    mlflow.set_tracking_uri(SERVER)
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    if args.verify:
        verify(args.verify)
        return
    root = Path.cwd()
    config = settings(root / "backtest.toml", args.trials)
    sql = (root / SQL_PATH).read_text(encoding="utf-8")
    mlflow.MlflowClient().search_experiments(max_results=1)
    execute(root, extract(root, sql), sql, config)


if __name__ == "__main__":
    main()

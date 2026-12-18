"""Register the frozen batch rule and verify its packaged code in a new process."""

import argparse
import subprocess
import sys
import tempfile
from datetime import date
from importlib.metadata import version
from pathlib import Path

import mlflow
import pandas as pd

from forecasting_final import SELECTED_CATEGORIES
from forecasting_predictor import predict_next_week

ROOT = Path(__file__).resolve().parents[1]
NAME = "olist-weekly-naive"
MODULES = (
    "forecasting_predictor",
    "forecasting_final",
    "forecasting_baselines",
    "forecasting_data",
)
CHECK = """
import sys
from pathlib import Path
import mlflow
import pandas as pd

mlflow.set_tracking_uri(sys.argv[1])
mlflow.set_registry_uri(sys.argv[1])
model = mlflow.pyfunc.load_model(sys.argv[2])
if Path(sys.modules['forecasting_predictor'].__file__).parent.name != 'code':
    raise RuntimeError('Predictor was not loaded from the model bundle.')
frame = pd.read_csv('input.csv')
expected = pd.read_csv('expected.csv')
pd.testing.assert_frame_equal(model.predict(frame), expected, check_dtype=False)
for invalid in (frame.iloc[:-1], frame.assign(item_count=-1)):
    try:
        model.predict(invalid)
    except ValueError:
        continue
    raise RuntimeError('Invalid input accepted.')
"""


def example():
    counts = pd.Series(range(len(SELECTED_CATEGORIES)), index=SELECTED_CATEGORIES)
    expected = predict_next_week(
        counts, source_week=date(2018, 8, 20), forecast_week=date(2018, 8, 27)
    )
    frame = counts.rename_axis("category").reset_index(name="item_count")
    frame["source_week"] = "2018-08-20"
    return frame.iloc[::-1].reset_index(drop=True), expected


def publish(uri, promote=None):
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(uri)
    client = mlflow.MlflowClient()
    frame, expected = example()
    if promote is None:
        exp = client.get_experiment_by_name("olist-model-packaging")
        eid = (
            exp.experiment_id
            if exp
            else client.create_experiment("olist-model-packaging")
        )
        with mlflow.start_run(experiment_id=eid, run_name="frozen-naive"):
            info = mlflow.pyfunc.log_model(
                name="weekly_naive",
                python_model=str(ROOT / "scripts" / "weekly_model.py"),
                code_paths=[str(ROOT / "src" / f"{name}.py") for name in MODULES],
                input_example=frame,
                signature=mlflow.models.infer_signature(frame, expected),
                pip_requirements=[
                    f"{p}=={version(p)}" for p in ("mlflow", "pandas", "numpy")
                ],
            )
            number = mlflow.register_model(info.model_uri, NAME).version
        alias = "challenger"
    else:
        number = str(promote)
        record = client.get_model_version(NAME, number)
        if record.tags.get("contract") != "passed":
            raise ValueError("Select a previously verified version.")
        alias = "champion"
    with tempfile.TemporaryDirectory() as tmp:
        frame.to_csv(Path(tmp) / "input.csv", index=False)
        expected.to_csv(Path(tmp) / "expected.csv", index=False)
        subprocess.run(
            [sys.executable, "-E", "-P", "-c", CHECK, uri, f"models:/{NAME}/{number}"],
            check=True,
            cwd=tmp,
            timeout=120,
        )
    client.set_model_version_tag(NAME, number, "contract", "passed")
    previous = client.get_registered_model(NAME).aliases.get(alias)
    print(f"Previous {alias}: {previous}", flush=True)
    client.set_registered_model_alias(NAME, alias, number)
    print(f"Verified models:/{NAME}@{alias} -> v{number}")
    return number


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--promote", type=int, metavar="VERIFIED_VERSION")
    publish("http://127.0.0.1:5000", parser.parse_args().promote)

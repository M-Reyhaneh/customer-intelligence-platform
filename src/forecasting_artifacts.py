"""Validate, fingerprint and publish batch forecast artifacts."""

import hashlib
import json
import platform
import shutil
import subprocess
from datetime import UTC, date, datetime
from importlib.metadata import version
from numbers import Integral
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from forecasting_batch_data import SOURCE_COLUMNS
from forecasting_db import SourceWeekExtract
from forecasting_final import SELECTED_CATEGORIES
from forecasting_predictor import FORECAST_COLUMNS

DECISION_COMMIT = "b2991d49868f7d0bf407c165e1fd2c1c4ca865bc"
RUNTIME_PACKAGES = (
    "numpy", "pandas", "matplotlib", "scipy", "scikit-learn",
    "psycopg", "python-dotenv",
)


def validate_forecast_output(
    forecast: pd.DataFrame, *, source_week: date, forecast_week: date
) -> None:
    """Reject output that violates the forecast schema."""
    if (
        not isinstance(forecast, pd.DataFrame)
        or tuple(forecast.columns) != FORECAST_COLUMNS
        or len(forecast) != len(SELECTED_CATEGORIES)
    ):
        raise ValueError("Invalid forecast schema or row count.")

    for field, expected in (
        ("category", list(SELECTED_CATEGORIES)),
        ("source_week", [source_week.isoformat()] * len(forecast)),
        ("forecast_week", [forecast_week.isoformat()] * len(forecast)),
        ("model", ["naive"] * len(forecast)),
    ):
        if not all(
            isinstance(value, str) and value == target
            for value, target in zip(forecast[field], expected, strict=True)
        ):
            raise ValueError(f"Invalid forecast {field}.")

    if any(
        isinstance(value, bool) or not isinstance(value, Integral) or value < 0
        for value in forecast["prediction"]
    ):
        raise ValueError("Forecast predictions must be nonnegative integers.")


def csv_bytes(frame: pd.DataFrame) -> bytes:
    """Use a fixed encoding and line ending on every platform."""
    return frame.to_csv(index=False, lineterminator="\n").encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def input_sha256(weekly: pd.DataFrame) -> str:
    """Fingerprint all validated sparse rows, independent of row order."""
    canonical = weekly.loc[:, list(SOURCE_COLUMNS)].sort_values(
        ["week_start", "category"]
    )
    return sha256(csv_bytes(canonical))


def git_provenance(repo_root: Path) -> tuple[str, bool | None]:
    """Report checkout revision and dirty status, or explicitly unknown."""
    git = shutil.which("git")
    if git is None:
        return "unknown", None

    def git_output(*args: str) -> str:
        return subprocess.run(
            [git, "-C", str(repo_root), *args],
            check=True, capture_output=True, text=True, timeout=5,
        ).stdout.strip()

    try:
        if Path(git_output("rev-parse", "--show-toplevel")).resolve() != repo_root.resolve():
            return "unknown", None
        if Path(__file__).resolve() != (repo_root / "src" / Path(__file__).name).resolve():
            return "unknown", None
        revision = git_output("rev-parse", "HEAD")
        if not revision:
            return "unknown", None
        return revision, bool(git_output("status", "--porcelain"))
    except (OSError, subprocess.SubprocessError, ValueError):
        return "unknown", None


def build_run_metadata(
    extracted: SourceWeekExtract,
    forecast: pd.DataFrame,
    forecast_csv: bytes,
    *,
    repo_root: Path,
) -> dict:
    """Record evidence from an already validated historical run."""
    revision, dirty = git_provenance(repo_root)
    return {
        "contract_version": 1,
        "model": "naive",
        "decision_commit": DECISION_COMMIT,
        "code_revision": revision,
        "dirty_tree": dirty,
        "source_week": extracted.source_week.isoformat(),
        "forecast_week": extracted.forecast_week.isoformat(),
        "run_timestamp_utc": datetime.now(UTC).isoformat(),
        "python": platform.python_version(),
        "packages": {name: version(name) for name in RUNTIME_PACKAGES},
        "input_sha256": input_sha256(extracted.weekly),
        "coverage_dates": sorted({day.isoformat() for day in extracted.coverage_dates}),
        "reconciled_item_count": int(extracted.expected_total),
        "forecast_rows": len(forecast),
        "forecast_sha256": sha256(forecast_csv),
    }


def ensure_new_run_directory(output_dir: Path) -> None:
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError("Run directory already exists; choose a new directory.")


def publish_artifacts(
    output_dir: Path, *, forecast_csv: bytes, metadata: dict
) -> Path:
    """Stage both files on the same filesystem and publish by directory rename.

    Intended for an ordinary local filesystem without external mutation of
    the destination. Existing successful (nonempty) runs are not replaced.
    This is not a crash-durability guarantee or a distributed transaction.
    """
    ensure_new_run_directory(output_dir)
    metadata_bytes = (json.dumps(metadata, indent=2, sort_keys=True) + "\n").encode("utf-8")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".forecast-stage-", dir=output_dir.parent) as temp:
        staging = Path(temp) / "run"
        staging.mkdir()
        (staging / "forecast.csv").write_bytes(forecast_csv)
        (staging / "run_metadata.json").write_bytes(metadata_bytes)
        ensure_new_run_directory(output_dir)
        staging.rename(output_dir)
    return output_dir

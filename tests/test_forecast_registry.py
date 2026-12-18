"""Offline registry smoke test with a disposable SQLite database."""

import runpy
from pathlib import Path

import pytest

mlflow = pytest.importorskip("mlflow")


def test_registry(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[1] / "scripts" / "register_forecast.py"
    script = runpy.run_path(str(path))
    monkeypatch.chdir(tmp_path)
    uri = "sqlite:///" + (tmp_path / "tracking.db").as_posix()
    original = mlflow.get_tracking_uri(), mlflow.get_registry_uri()
    try:
        number = script["publish"](uri)
        client = mlflow.MlflowClient()
        name = script["NAME"]
        aliases = client.get_registered_model(name).aliases
        assert set(aliases) == {"challenger"}
        assert str(aliases["challenger"]) == str(number)
        script["publish"](uri, number)
        champion = client.get_model_version_by_alias(name, "champion")
        assert str(champion.version) == str(number)
    finally:
        mlflow.set_tracking_uri(original[0])
        mlflow.set_registry_uri(original[1])

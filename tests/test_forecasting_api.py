"""Check local HTTP behavior without contacting a live tracking server."""

import runpy
from datetime import date, timedelta
from pathlib import Path

import pytest

pytest.importorskip("mlflow")
pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient

from forecasting_api import EXAMPLE, create_app
from forecasting_predictor import predict_next_week


class Stub:
    def predict(self, frame):
        source = date.fromisoformat(frame.source_week.iloc[0])
        return predict_next_week(
            frame.set_index("category").item_count,
            source_week=source,
            forecast_week=source + timedelta(days=7),
        )


def test_contract():
    with TestClient(create_app(lambda: ("7", Stub()))) as client:
        assert client.get("/ready").json()["model_version"] == "7"
        assert client.get("/metadata").json()["categories"] == list(EXAMPLE["counts"])
        first = client.post("/forecast", json=EXAMPLE)
        assert first.status_code == 200
        assert first.json() == client.post("/forecast", json=EXAMPLE).json()
        rows = first.json()["predictions"]
        assert len(rows) == 10
        assert {row["forecast_week"] for row in rows} == {"2018-08-27"}
        assert {row["category"]: row["prediction"] for row in rows} == EXAMPLE["counts"]


def test_invalid_requests():
    with TestClient(create_app(lambda: ("7", Stub()))) as client:
        for change in [
            {"counts": {}},
            {"counts": EXAMPLE["counts"] | {"secret": 1}},
            {"horizon": 2},
            {"source_week": "2018-08-21"},
            {"source_week": "2099-01-05"},
            {"source_week": "2018-02-30"},
            {"source_week": 1},
        ]:
            response = client.post("/forecast", json=EXAMPLE | change)
            assert response.status_code == 422
            assert "secret" not in response.text
        for bad in (True, None, 1.5, -1, 2**63, "secret"):
            counts = EXAMPLE["counts"] | {"toys": bad}
            response = client.post("/forecast", json=EXAMPLE | {"counts": counts})
            assert response.status_code == 422
            assert "secret" not in response.text


def test_unavailable():
    def missing():
        raise RuntimeError("secret")

    for loader in (missing, lambda: ("9", object())):
        with TestClient(create_app(loader)) as client:
            assert client.get("/health").status_code == 200
            assert client.get("/ready").status_code == 503
            response = client.post("/forecast", json=EXAMPLE)
            assert response.status_code == 503
            assert "secret" not in response.text


def test_failed_prediction(monkeypatch):
    model = Stub()
    with TestClient(create_app(lambda: ("7", model))) as client:

        def broken(frame):
            raise RuntimeError("secret")

        monkeypatch.setattr(model, "predict", broken)
        response = client.post("/forecast", json=EXAMPLE)
        assert response.status_code == 500
        assert "secret" not in response.text


def test_packaged_champion(tmp_path, monkeypatch):
    import mlflow

    script = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "scripts/register_forecast.py")
    )
    monkeypatch.chdir(tmp_path)
    uri = "sqlite:///" + (tmp_path / "registry.db").as_posix()
    original = mlflow.get_tracking_uri(), mlflow.get_registry_uri()
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    try:
        number = script["publish"](uri)
        with TestClient(create_app()) as client:
            assert client.get("/ready").status_code == 503
        script["publish"](uri, number)
        with TestClient(create_app()) as client:
            response = client.post("/forecast", json=EXAMPLE)
            assert response.status_code == 200
            assert response.json()["model_version"] == str(number)
            assert len(response.json()["predictions"]) == 10
    finally:
        mlflow.set_tracking_uri(original[0])
        mlflow.set_registry_uri(original[1])

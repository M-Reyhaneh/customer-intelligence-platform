"""Local one-week inference for already reconciled category counts."""

import logging
import os
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Annotated, Literal

import mlflow
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from forecasting_final import SELECTED_CATEGORIES

NAME = "olist-weekly-naive"
Count = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]
EXAMPLE = {
    "source_week": "2018-08-20",
    "counts": dict(
        zip(SELECTED_CATEGORIES, range(len(SELECTED_CATEGORIES)), strict=True)
    ),
}


class Week(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [EXAMPLE]})
    source_week: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    counts: dict[str, Count]

    @field_validator("source_week")
    @classmethod
    def monday(cls, value):
        day = date.fromisoformat(value)
        if day.weekday() or day > date.today() - timedelta(days=7):
            raise ValueError("Use the Monday of a completed week.")
        return value

    @field_validator("counts")
    @classmethod
    def categories(cls, value):
        if set(value) != set(SELECTED_CATEGORIES):
            raise ValueError("Supply exactly the ten categories listed in /metadata.")
        return value


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid")
    forecast_week: str
    source_week: str
    category: str
    prediction: Count
    model: Literal["naive"]


class Forecast(BaseModel):
    model_version: str
    predictions: list[Row]


def load_champion():
    uri = os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000")
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(uri)
    record = mlflow.MlflowClient().get_model_version_by_alias(NAME, "champion")
    if record.tags.get("contract") != "passed":
        raise ValueError("Unverified model")
    version = str(record.version)
    return version, mlflow.pyfunc.load_model(f"models:/{NAME}/{version}")


def infer(model, week):
    frame = pd.DataFrame(
        {
            "source_week": week.source_week,
            "category": list(SELECTED_CATEGORIES),
            "item_count": [week.counts[key] for key in SELECTED_CATEGORIES],
        }
    )
    result = model.predict(frame)
    rows = [Row.model_validate(row) for row in result.to_dict("records")]
    target = (date.fromisoformat(week.source_week) + timedelta(days=7)).isoformat()
    if (
        not result.columns.is_unique
        or tuple(r.category for r in rows) != SELECTED_CATEGORIES
    ):
        raise ValueError("Invalid output scope")
    for row in rows:
        if (
            row.source_week != week.source_week
            or row.forecast_week != target
            or row.prediction != week.counts[row.category]
        ):
            raise ValueError("Frozen rule contract mismatch")
    return rows


def create_app(loader=load_champion):
    @asynccontextmanager
    async def lifespan(app):
        app.state.active = None
        try:
            version, model = loader()
            infer(model, Week.model_validate(EXAMPLE))
            app.state.active = (version, model)
        except Exception:  # noqa: BLE001 - isolate third-party errors at HTTP boundary
            logging.getLogger(__name__).error(
                "Check MLflow and verified champion, then restart."
            )
        yield
        app.state.active = None

    app = FastAPI(title="Olist weekly forecast", version="1", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc):
        # Exclude raw inputs, including unexpected keys.
        return JSONResponse(
            status_code=422,
            content={
                "detail": [
                    {
                        "field": next(
                            (x for x in err["loc"] if x in ("counts", "source_week")),
                            "body",
                        ),
                        "message": err["msg"],
                    }
                    for err in exc.errors()[:5]
                ]
            },
        )

    def active():
        if app.state.active is None:
            raise HTTPException(
                503, "Verified champion unavailable. Check MLflow and restart."
            )
        return app.state.active

    @app.get("/health")
    def health():
        return {"status": "alive"}

    @app.get("/ready")
    def ready():
        return {"status": "ready", "model_version": active()[0]}

    @app.get("/metadata")
    def metadata():
        return {
            "model": NAME,
            "model_version": active()[0],
            "alias_at_startup": "champion",
            "categories": SELECTED_CATEGORIES,
            "horizon_weeks": 1,
            "schema_version": 1,
        }

    @app.post("/forecast")
    def forecast(week: Week) -> Forecast:
        """Send ten verified counts from a completed Monday-start week."""
        version, model = active()
        try:
            return Forecast(model_version=version, predictions=infer(model, week))
        except Exception:  # noqa: BLE001 - isolate third-party errors at HTTP boundary
            raise HTTPException(500, "Model inference failed.") from None

    return app


app = create_app()

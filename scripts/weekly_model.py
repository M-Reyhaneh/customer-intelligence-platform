"""MLflow model from code. Upstream must supply one complete, reconciled week."""

from datetime import date, timedelta

import mlflow

from forecasting_predictor import predict_next_week


class WeeklyModel(mlflow.pyfunc.PythonModel):
    def predict(self, context, model_input):
        frame = model_input[["source_week", "category", "item_count"]]
        if frame.isna().any().any() or frame.source_week.nunique() != 1:
            raise ValueError("Expected one source week and no missing values.")
        raw = frame.source_week.iloc[0]
        source = date.fromisoformat(raw)
        if source.isoformat() != raw:
            raise ValueError("Expected YYYY-MM-DD.")
        return predict_next_week(
            frame.set_index("category").item_count,
            source_week=source,
            forecast_week=source + timedelta(days=7),
        )


mlflow.models.set_model(WeeklyModel())

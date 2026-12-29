# Local weekly forecast API

This demo serves the verified frozen naive rule. Only use trusted MLflow
artifacts. Keep both services bound to loopback. There is no authentication.
For real data use the batch pipeline to check coverage and reconciliation.
This endpoint cannot establish whether client-supplied counts are complete.

Start the existing MLflow server from its original directory and database.
Use a second PowerShell window in the repository with the virtual environment active.

```powershell
python -m pip install --isolated -e ".[api]" "httpx>=0.28,<1"
python -m uvicorn forecasting_api:app --host 127.0.0.1 --port 8000
```

MLFLOW_TRACKING_URI defaults to http://127.0.0.1:5000. The API resolves
olist-weekly-naive@champion once on startup, checks the contract tag, loads
the numbered version and tests a synthetic input. Restart after promotion,
rollback or a failed startup check. See [registry instructions](forecast_registry.md).

Open http://127.0.0.1:8000/docs and use POST /forecast, Try it out, Execute.
The synthetic example repeats counts 0 through 9 for the week of 2018-08-27.
Input requires one YYYY-MM-DD Monday at least seven days before the local date
and all ten category keys with nonnegative signed 64-bit integer values.
The horizon is fixed at one week. No database query or artifact publication occurs.

* GET /health checks the process.
* GET /ready checks that a model passed startup validation.
* GET /metadata reports the pinned version, schema, categories and horizon.
* POST /forecast returns the model version and ten ordered predictions.

HTTP 422 indicates invalid input. HTTP 503 means the model was unavailable
or incompatible on startup. Check the registry and restart. HTTP 500 indicates
inference or output contract failure. The service never falls back to challenger.

Run `python -m pytest tests/test_forecasting_api.py -q` with pytest installed.
Tests use a disposable SQLite registry and do not change your MLflow server.

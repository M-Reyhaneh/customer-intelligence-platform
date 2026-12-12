# Reliable batch forecasting — contract v1 (P1-3.1)

Status: proposed contract, pending review and implementation. Base: `6f2c8cecae6c63d7946b304a594e44d8cf1e816e`. P1-2 model selection, historical metrics, artifacts and evaluation code remain frozen.

## Purpose and scope

Deliver one weekly point forecast per frozen category for operational planning / historical replay. Predict recorded order-item counts by purchase date across all order statuses, not delivered sales, inventory requirements or unconstrained demand. Reuse the exact category tuple in `forecasting_final.SELECTED_CATEGORIES`, the last-week naive rule, and the aggregation semantics of `sql/27_forecasting_weekly_items.sql`. No fitting, reselection, holdout scoring or model tuning in this delivery workflow. Olist is a historical snapshot; do not advertise live forecasting or reconstruct actual data availability at past origins.

## Request and time boundary

- Explicit `forecast_week`: ISO calendar date (YYYY-MM-DD), Monday, in the source purchase-date calendar.
- `source_week = forecast_week - 7 days`. Extract only the half-open interval [source_week, forecast_week), using bound SQL date parameters.
- The source interval must have elapsed and its coverage must be verified. Historical replay is allowed; no automatic fallback to an older week when data are missing. Do not silently roll a non-Monday date to Monday.
- The command receives an explicit output directory and DB connection configuration; reuse existing DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD environment convention. Never log or serialize credentials.

## Database and input contracts

Reuse the existing SQL query, with all categories included for reconciliation. In one read-only, repeatable-read transaction, collect:
1. Sparse category/week aggregate: `week_start`, `category`, `item_count`.
2. Distinct purchase dates from analytics.fact_orders for the same interval.
3. Independent count of analytics.fact_order_items for the same interval.

Validate before prediction:
- Nonempty sparse aggregate, required columns, valid source Monday only, nonempty string categories, unique category/week keys, finite strictly positive integer counts. Reject invalid values; do not silently coerce fractional counts or drop duplicate rows.
- All seven dates must be present in the order-date coverage evidence and aggregate item sum must equal the independent count. This deliberately conservative historical Olist coverage policy is a necessary sanity check, not proof of upstream ingestion completeness. In a live system replace or augment it with a trusted ingestion watermark and completeness checks.
- Only after coverage and reconciliation succeed, restrict to the frozen category scope and fill absent category rows with zero **recorded items**. Other valid categories are ignored for prediction, not for reconciliation. No data from the target week may enter the predictor.

The inference-specific validator must not reuse the fixed historical calendar or training selection in `build_weekly_panel`; preserve historical evaluation behavior.

## Prediction and output

A pure predictor consumes a validated, dense vector of the 10 frozen categories with nonnegative integer counts, using the preceding completed week only. It returns those counts unchanged as next-week predictions. The batch path must not need target actuals or call the holdout evaluator.

Forecast CSV schema (stable order):

| Field | Type / meaning |
|---|---|
| forecast_week | ISO date, Monday of target week |
| source_week | ISO date, preceding Monday |
| category | frozen category identifier |
| prediction | nonnegative integer recorded-item point forecast |
| model | literal naive |

Exactly 10 unique rows, one per frozen category, in frozen tuple order; all dates and model labels match the request. No actuals or evaluation metrics in this artifact.

Companion `run_metadata.json`: contract version, model identifier, frozen decision commit, code revision (or explicitly unknown), dirty-tree status if available, forecast/source dates, UTC run timestamp, package/Python versions, canonical input SHA-256 (sorted sparse rows including all categories), source coverage dates, reconciled item count, forecast row count and forecast CSV SHA-256. Hashes fingerprint observed input/output; they are not a database snapshot or proof that the run used only available historical data.

## Failure and publication behavior

- Fail clearly on invalid request/configuration, connection or query failure, coverage/reconciliation failure, invalid input/output or artifact-write failure. No fallback forecast and no silent partial success.
- CLI success exit code 0; failures nonzero. Log stage, dates, row counts and safe error context without credentials or raw customer data.
- Publish CSV and metadata together via a staging directory on the same filesystem and a final directory rename. The requested run directory must not already exist; never overwrite a previous successful run. Clean staging on handled failures. This is a simple local-filesystem publication strategy, not a distributed transaction.
- Identical verified input and model produce identical forecast content; timestamps may differ. Rerun to a new directory and compare hashes; existing directories are rejected rather than silently overwritten.

## Acceptance evidence for later tasks

- Pure predictor: exact previous-week counts, zero count, frozen order, no target actual dependency; reject missing/extra/duplicate categories and invalid counts at its boundary.
- Extraction/validation: parameterized exact interval, duplicate and malformed data, missing date coverage, mismatched total, missing category with verified coverage.
- CLI/pipeline: one successful historical replay from PostgreSQL for forecast week 2018-08-27 (source 2018-08-20 through 2018-08-26); exactly 10 predictions and matching metadata; failure leaves no newly published success directory; rerun yields identical forecast hash.
- Regression: existing historical artifacts and model decision unchanged; existing suite plus new targeted tests and lint pass. Use synthetic inputs for negative tests; do not use holdout outcomes to change model decisions.

Implementation order: pure predictor and tests; database extraction/configuration and validation; pipeline and artifact writing; CLI/logging; integration tests/CI; monitoring and system-design review. No FastAPI, model registry, scheduler, Docker or cloud requirement for this gate.

## Command-line interface

Install from the checkout with `python -m pip install -e .`. From the repository root:

```powershell
olist-forecast --forecast-week 2018-08-27 --output-dir reports/forecasting_runs/cli-01 --env-file .env
```

`python -m forecasting_cli` accepts the same arguments. `--repo-root` defaults to the working directory and must identify the trusted checkout containing the SQL. Paths are relative to the current working directory unless absolute. Omit `--env-file` to use process environment only. No password argument is accepted.

Exit codes: 0 success/help, 2 invalid command-line usage, 1 handled runtime failure, 130 keyboard interruption caught during execution. Logs go to standard error; stages, safe counts and elapsed seconds are reported without raw driver exception text, configuration values or credentials. Unexpected runtime errors produce a generic failure message rather than a traceback at the CLI boundary. The Python API still raises exceptions for programmatic callers.

## Integration tests and continuous integration

The default local suite uses synthetic unit-test inputs and skips the three PostgreSQL integration cases unless explicitly enabled. Run `python -m pytest -q -m "not integration"` for the unit/regression suite. GitHub Actions uses a disposable PostgreSQL 16 service, Python 3.14.4, the installed CLI, and the real project SQL. It verifies source-window boundaries, zero filling, coverage, reconciliation, artifact hashes, repeated runs and rejection of invalid extracts. It does not download Olist or connect to a production database.

The integration tests require `OLIST_RUN_INTEGRATION=1` and process DB_* variables targeting a dedicated empty database named `olist_forecast_test`. They create and remove their own synthetic analytics schema and refuse to run if that schema already exists. Never point them at the Olist database. CI uses a public synthetic password for its ephemeral service only; do not reuse it elsewhere.

CI runs on branch pushes and pull requests targeting main with read-only repository permissions. Dependency minimums remain in pyproject.toml; CI resolves compatible releases, so this is not a fully locked environment. No deployment is performed.

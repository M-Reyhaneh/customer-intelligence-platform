# Replaying the exploratory Olist comparison

Run from the repository root with the existing PostgreSQL .env and project SQL.
Start the local MLflow server on 127.0.0.1:5000 in its existing data directory.
Install the optional dependencies in the project virtual environment:

    python -m pip install -e ".[dev,backtest]"
    olist-backtest --help
    olist-backtest
    olist-backtest --verify PARENT_RUN_ID

The module form is python -m forecasting_backtest. The old forecasting_tracking
command still replays the original three candidates. The batch predictor and
the frozen model decision are unchanged. No model is promoted by this command.

## Protocol

- Read only the 65 development weeks in one repeatable-read transaction with
  weekly count reconciliation. The exclusive upper bound is 2018-05-07.
  The evaluation assumes the same completed historical snapshot as P1-2.
  Totals cannot detect every missing day or recreate ingestion time.
- One-step expanding forecasts, all statuses, purchase-week recorded item
  counts, 10 outer categories selected on the original 49 training weeks.
  Each origin refits preprocessing and model on strictly earlier labels.
- The inner search uses the final eight training weeks as rolling origins.
  Select up to ten categories on the preceding 41 weeks (at least 90% active,
  ranked by recorded count then name). This inner scope may differ from the
  outer one. Do not use the outer weeks or holdout for trial selection.
- Default budget: eight sequential Optuna TPE trials per family (first four
  random), seed 42. Minimize pooled inner MAE. See suggest() in
  src/forecasting_candidates.py for ranges. This is a bounded exploration.
  A selected trial may be worse than the initial configuration. Use
  --trials 0 for a comparison without tuning. The upper limit is 50 per family.
- Fixed candidates: last week, 52-week seasonal lag, Ridge, CART, LightGBM
  and XGBoost. Tuning adds four variants. An annual 52-week lag approximates
  seasonality and does not align movable holidays. No imputation for missing
  history. The first three validation origins have only 49-51 preceding weeks.
- full_16.csv uses 160 rows per non-seasonal candidate; common_13.csv uses 130
  rows per candidate including seasonal. Each delta subtracts naive MAE on
  exactly the same keys. Negative is better. Positive bias is overprediction.
  Undefined WAPE or MASE is omitted from MLflow metrics. Scaling for MASE
  uses the original training set. Weekly steps 0-15 reflect the original
  calendar, so seasonal begins at 3.
- Validation was previously inspected. Treat these results as exploratory.
  No re-selection on the already evaluated historical test period. Any future
  promotion requires fresh evidence and separate packaging and service checks.

## Reading the experiment

Open olist-development-backtest, then the walk-forward parent. Check protocol,
environment, input fingerprint, Git revision and dirty flag. A dirty revision
does not reconstruct the checkout. Keep a reviewed commit for a clean replay.
The parent includes both tables, a weekly MAE plot, selected trials when tuning,
and a manifest of child IDs and prediction hashes. Browse child runs filtered
by phase=inner_search or phase=outer_validation. Compare full_MAE only within
full coverage, common_MAE for seasonal. The inner_MAE field is for tuning only.
Predictions, weekly and category reports live on the evaluation children.
Tree importances are native per-fit quantities (split count for LightGBM,
gain for XGBoost, impurity for CART). Interpret within model only; they do
not establish causal effects. Local artifacts include aggregated item counts.
Do not upload private data or credentials.

Verify in a new process using the parent ID. This checks hashes, model scope,
residuals and recomputed pooled metrics against CSV and MLflow without a DB
query. It does not rerun training. For repeatability, execute the command twice
with identical inputs and dependencies and compare the tables, allowing for
floating-point variation. IDs and timestamps differ. No weights are registered.

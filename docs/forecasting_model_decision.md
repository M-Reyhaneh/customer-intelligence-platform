# Frozen forecasting decision — P1-2

## Decision before final holdout evaluation

Development evidence: commit `4a0490529dd28833e710439ae224803701a4a477`, notebook 10 and its executed HTML report.
Ten configurations were evaluated on identical 16 validation origins. Last-week naive had the lowest pooled MAE (18.1875 items; displayed 18.188). The strongest smoothing candidate was damped Holt (18.894); direct Ridge and residual Ridge reached 22.489 and 22.517 respectively. No further feature, model, parameter or category search is authorized in this milestone.

- Selected model: last-week naive, one forecast per category and Monday-start target week, using the immediately preceding completed week's recorded item count. No fitted parameters.
- Target: recorded order-item count by purchase date, all statuses; not delivered sales, unconstrained demand or stock requirements.
- Categories fixed from initial training: bed_bath_table, sports_leisure, furniture_decor, health_beauty, computers_accessories, housewares, toys, garden_tools, watches_gifts, cool_stuff.
- Training: 2017-02-06 inclusive to 2018-01-15 exclusive (49 weeks).
- Validation: 2018-01-15 inclusive to 2018-05-07 exclusive (16 weeks).
- Test: 2018-05-07 inclusive to 2018-08-27 exclusive (16 weeks).
- Test protocol: one-step expanding information set; reveal each actual only after predicting its week. First test forecast uses the final validation week's actual. No test-driven change to the selected model.
- Primary metric: pooled MAE across 160 category-weeks. Secondary RMSE, WAPE, MASE (fixed initial-training category scales), signed bias (prediction minus actual). Report category and week breakdowns and largest errors. Compare against the frozen model's own validation results; no retrospective test leaderboard.
- Reproduce the development reference and check category scope before evaluating test. Fail on coverage or reconciliation mismatch.
- Historical data limitations: prior whole-window descriptive profiling was viewed; this is not a prospectively blind experiment. Item availability at forecast origin is assumed, no registration-time history. Weekly aggregation cannot establish unconstrained demand or intraweek seasonality. No operational cost threshold or interval coverage target supplied. Category-week errors are dependent.

The residual experiment was motivated by observed validation results. Negative results are retained. Any future research triggered by final test findings would require a new evaluation window, not retuning against this holdout.

Model decision recorded before the final evaluation notebook is run; this document does not assert test performance or production readiness.

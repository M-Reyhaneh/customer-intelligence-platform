# Weekly Olist forecasting | MLflow results

**Decision: keep the last-week naive forecast for the batch CLI.** Repeating
the previous week's recorded item count yielded the lowest validation MAE
on both evaluation windows. The closest learned model over all 16 weeks,
a tuned decision tree, missed by 3.13 more items per category-week on average.

## What was compared

Forecasts target recorded order items across all order statuses, grouped by
purchase week and category. They do not measure latent demand or delivered
sales. At each Monday origin, the model uses completed weeks only.

- The first 49 weeks define the training period. The outer comparison covers
  10 categories over 16 Mondays from 2018-01-15 through 2018-04-30.
- Optuna minimized MAE over the last eight training weeks, using eight trials
  per family. Inner category selection used the preceding 41 weeks.
- The MLflow experiment contains one parent, 32 search trials and 10 evaluation
  runs. The validation period had been inspected before this experiment.
  These are exploratory comparisons, not an independent test of new models.

## Validation results

Lower is better. MAE is measured in items per category-week. WAPE divides
total absolute error by total actual items. Compare values within each column.
The 52-week baseline lacks three initial origins. The matched window starts
on 2018-02-05 and uses exactly the same 130 observations for every model.

| Model | MAE, 16 weeks | WAPE, 16 weeks | MAE, 13 matched weeks | WAPE, 13 matched weeks |
|---|---:|---:|---:|---:|
| Last-week naive | **18.1875** | **15.46%** | **18.7846** | **15.83%** |
| Tree, tuned | 21.3171 | 18.12% | 21.1664 | 17.83% |
| LightGBM | 22.2847 | 18.94% | 20.8615 | 17.58% |
| Ridge | 22.4888 | 19.12% | 20.5710 | 17.33% |
| Ridge, tuned | 22.6820 | 19.28% | 21.0420 | 17.73% |
| XGBoost | 23.7022 | 20.15% | 22.5662 | 19.01% |
| Tree | 24.4427 | 20.78% | 23.1003 | 19.46% |
| XGBoost, tuned | 24.8247 | 21.10% | 23.5407 | 19.83% |
| LightGBM, tuned | 26.5383 | 22.56% | 26.3360 | 22.19% |
| Seasonal naive, lag 52 | — | — | 80.0846 | 67.48% |

## What tuning changed

Only the decision tree improved on its initial configuration over the full
validation period. Its MAE fell by 12.8%. A negative change indicates improvement.
The inner scores use different weeks and potentially different categories.

| Family | Selected settings (rounded) | Inner MAE | Change in outer MAE |
|---|---|---:|---:|
| Ridge | alpha=2.32614 | 45.98 | +0.19 |
| Tree | max_depth=3, min_samples_leaf=31 | 51.74 | -3.13 |
| LightGBM | max_depth=2, n_estimators=45, learning_rate=0.02316, num_leaves=4 | 50.92 | +4.25 |
| XGBoost | max_depth=3, n_estimators=30, learning_rate=0.04042, min_child_weight=10 | 49.79 | +1.12 |

Eight trials per family provide limited evidence about the wider search
space. The results alone cannot explain why a particular configuration lost.

## Historical holdout and evidence

The previously frozen naive model recorded **MAE 28.65** on the separate
historical holdout. The new candidates were not evaluated on that holdout.
The validation results do not establish future performance.

- Local experiment: `olist-development-backtest`, 2026-12-17.
- Parent run: `535ecbe870434e13a83d3a093ce9d141`.
- Source: reported CLI tables and `selected_trials.json`. This summary
  was transcribed from those outputs. Independent artifact verification
  and a second run on the original data were not confirmed.
- The implementation was committed after the run as `b67cf11`.
  The local MLflow store is separate from this repository.
- [Backtest protocol and commands](forecasting_backtest.md)
- [Historical evaluation and reliability](batch_forecasting_reliability.md)

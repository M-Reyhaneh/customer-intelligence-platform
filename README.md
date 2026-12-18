# Olist Customer Intelligence Platform

An end-to-end e-commerce decision-intelligence project built on the public Olist marketplace dataset.

The project is designed as a coherent **data → SQL analytics → business decision → statistics → ML** portfolio story rather than a collection of disconnected notebooks.

## Current architecture

```text
Olist CSVs
  ↓
PostgreSQL raw tables
  ↓
typed staging views
  ↓
data-quality and integrity checks
  ↓
analytics star schema
  ↓
governed SQL metrics
  ↓
analytics notebooks / HTML reports
  ↓
statistics & experiment design
  ↓
weekly forecasting, MLflow backtests and batch prediction
```

### Stack

- PostgreSQL
- SQL
- Python
- Pandas / NumPy
- Matplotlib
- SciPy
- scikit-learn / LightGBM / XGBoost
- Optuna / MLflow
- Pytest / Ruff
- Power BI (small portfolio demo; final polish pending)

## Dataset

The source contains roughly 100K marketplace orders across nine related CSV datasets covering orders, customers, order items, products, sellers, payments, reviews, geolocation, and category translation.

## Key analytical findings

- **96,478 delivered orders**
- **13.22M BRL** delivered merchandise value
- **137.04 BRL** merchandise AOV
- **0.63%** cancellation rate
- Historical merchandise growth was primarily **order-volume driven**, not AOV-driven.
- Top 10 product categories generated roughly **62%** of delivered merchandise value.
- Customer behavior is strongly acquisition-driven: roughly **97%** of delivered customers purchased only once.
- Exact-month cohort retention after acquisition was generally **below 1%**.
- Historical 90-day second-purchase baseline: **2.28%**.
- Among customers who did return, first-vs-second order merchandise value showed **no meaningful average change** in the paired observational analysis.

These findings are descriptive/observational unless explicitly tested otherwise; the repository avoids causal claims that the data cannot support.

## Analytics model

The analytics layer separates two primary grains:

- `analytics.fact_orders` — one row per order
- `analytics.fact_order_items` — one row per order item

Dimensions include customers, products, sellers, and dates.

This prevents common fan-out errors such as directly joining orders, items, and payments and accidentally multiplying monetary measures.

## Metric governance

The project intentionally keeps these concepts separate:

- **Merchandise value** — product value only
- **Freight charged** — customer-facing freight amount
- **Checkout value** — merchandise + freight
- **Recorded payment value** — payment-table amount

No profit or margin is claimed because complete COGS, actual shipping cost, commission, and refund accounting are unavailable.

## Portfolio case studies

### 1. SQL analytics case study
`notebooks/02_sql_kpi_analysis.ipynb`

Selected PostgreSQL analyses are presented as business questions with visualizations and interpretation:

- executive KPIs
- monthly growth and AOV decomposition
- category concentration and growth drivers
- new vs returning customers
- cohort retention
- RFM segmentation
- historical customer value
- commercial KPI tree

The complete SQL implementation remains in `sql/`.

### 2. Statistics & experimentation
`notebooks/03_statistics_experimentation.ipynb`

Covers:

- paired first-vs-second order-value analysis
- confidence intervals
- effect size
- bootstrap robustness
- 90-day repeat baseline
- Type I / Type II error
- power and MDE
- prospective randomized A/B-test design
- guardrail metrics and limitations

Rendered report:

`reports/03_statistics_experimentation.html`

### 3. Weekly forecasting and MLflow

Across 160 category-week forecasts, repeating the previous week's count had
the lowest validation MAE (**18.19 items**). The strongest learned model, a
tuned decision tree, averaged **21.32**. The batch CLI retains the simpler rule.
On the separate historical holdout, the frozen rule's MAE was **28.65**.

[MLflow results and model decision](docs/mlflow_results.md) ·
[Backtest protocol](docs/forecasting_backtest.md)

## SQL implementation map

See `docs/sql_analysis_catalog.md` for a file-by-file map from engineering and business questions to the SQL implementation.

The current PostgreSQL analytics queries (`11+`) are canonical. Earlier SQLite exploratory queries are retained only as project history.

## Repository structure

```text
customer-intelligence-platform/
├── data/
├── docs/
├── notebooks/
│   ├── 01_data_loading_and_cleaning.ipynb
│   ├── 02_sql_kpi_analysis.ipynb
│   └── 03_statistics_experimentation.ipynb
├── reports/
├── sql/
├── src/
├── tests/
├── pyproject.toml
└── README.md
```

## Engineering principles

- preserve raw source truth
- explicitly type and standardize in staging
- validate keys, relationships, and domain rules
- keep analytical grain explicit
- prevent fan-out and leakage errors
- separate metric definition from presentation
- use temporal / leakage-safe validation for ML
- prefer meaningful baselines before complex models
- document limitations and uncertainty honestly

## Project status

**Completed:** PostgreSQL data foundation, staging, data quality, star schema, governed SQL analytics, customer/retention analysis, RFM, historical value analysis, statistics, experiment planning, weekly batch forecasting, and MLflow backtesting.

**In progress:** portfolio packaging of analytics outputs.

**Next:** model packaging and version management.

Power BI remains intentionally small and will be revisited for final portfolio polish rather than becoming a second analytics implementation.

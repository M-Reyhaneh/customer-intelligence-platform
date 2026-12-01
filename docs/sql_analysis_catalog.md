# SQL Analysis Catalog

This catalog maps the repository's SQL work to the business or engineering question each file answers. The `sql/` directory remains the implementation source of truth; portfolio notebooks and reports present selected results rather than duplicating every query.

## Data foundation and quality

| File | Purpose |
|---|---|
| `00_create_raw_tables.sql` | Create raw PostgreSQL tables that preserve source data. |
| `01_profile_raw_data.sql` | Profile source shapes, nulls, candidate keys, and data types. |
| `02_create_staging_views.sql` | Create typed, standardized staging views. |
| `03_check_referential_integrity.sql` | Check source relationships and orphaned keys. |
| `04_profile_domain_rules.sql` | Profile domain constraints and suspicious values. |
| `05_investigate_data_anomalies.sql` | Investigate timestamp, payment, and domain anomalies. |
| `06_data_quality_checks.sql` | Run explicit data-quality checks and error conditions. |
| `07_create_analytics_dimensions.sql` | Build analytics dimensions. |
| `08_create_fact_order_items.sql` | Build the order-item fact table at item grain. |
| `09_create_fact_orders.sql` | Build the order fact table at order grain with pre-aggregated measures. |
| `10_validate_analytics_model.sql` | Validate row counts, keys, reconciliations, and fact integrity. |

## Governed business analytics

| File | Business question / analytical purpose |
|---|---|
| `11_core_kpis.sql` | What is the scale of delivered commerce using governed merchandise, freight, checkout, payment, AOV, and cancellation definitions? |
| `12_monthly_kpis.sql` | How do core commerce KPIs change by month? |
| `13_comparable_monthly_trends.sql` | Is merchandise growth driven more by delivered-order volume or AOV in a comparable time window? |
| `14_category_performance.sql` | Which categories lead delivered merchandise value, order volume, item price, and share? |
| `15_category_monthly_trends.sql` | How do major categories move over time? |
| `16_november_category_growth_drivers.sql` | Which categories contributed most to the October→November 2017 merchandise-value increase? |
| `17_customer_identity_profile.sql` | How do `customer_id` and persistent `customer_unique_id` differ, and what does that imply for repeat analysis? |
| `18_new_vs_returning_customers.sql` | How much customer activity is new vs returning, and what share of delivered customers ever repeat? |
| `19_customer_cohort_retention.sql` | What is exact-month cohort retention in long form? |
| `20_cohort_retention_matrix.sql` | What does M0–M6 cohort retention look like for fully observable cohorts? |
| `21_rfm_customer_metrics.sql` | What are customer-level recency, frequency, and historical merchandise value distributions? |
| `22_rfm_customer_segments.sql` | How can observed RFM behavior be summarized into interpretable heuristic segments without splitting identical frequency values arbitrarily? |
| `23_customer_value_metrics.sql` | How do one-time and repeat customers differ in observed historical merchandise value? |
| `24_commercial_kpi_tree.sql` | How does delivered merchandise value decompose into active customers × orders/customer × AOV? |

## Statistics and experiment planning

| File | Statistical purpose |
|---|---|
| `25_first_vs_second_order_value.sql` | Build the paired first-vs-second delivered-order value dataset for observational inference. |
| `26_90_day_repeat_baseline.sql` | Estimate the historical 90-day second-purchase baseline with complete follow-up eligibility. |

## Legacy exploratory SQL

`01_basic_kpis.sql` and `02_customer_behavior.sql` belong to the earlier SQLite/order-level prototype. They are retained for project history, but **files 11+ and the PostgreSQL analytics layer are the canonical KPI definitions**.

## Presentation layer

Selected queries are executed and interpreted in:

- `notebooks/02_sql_kpi_analysis.ipynb` — portfolio analytics case study
- `notebooks/03_statistics_experimentation.ipynb` — inference and experiment design
- `reports/` — rendered HTML outputs

The notebooks intentionally do not paste every SQL file. They surface the most decision-relevant analyses while keeping the full implementation inspectable in `sql/`.

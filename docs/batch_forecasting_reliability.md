# Batch forecasting reliability and operations review — P1-3.7

Status: design and evidence review for a bounded historical batch system, not a live production deployment. Runtime behavior is unchanged. See [batch contract](batch_forecasting_contract.md), [frozen model decision](forecasting_model_decision.md) and [historical evaluation metrics](../reports/forecasting_final/metrics.csv).

## Architecture and ownership

```mermaid
flowchart TD
    A[Operator: weekly request] --> B[CLI / argparse]
    B --> C[Pipeline orchestrator]
    C --> D[Configuration from environment or explicit dotenv]
    C --> E[Read-only PostgreSQL extraction]
    D --> E
    E --> F[Coverage and reconciliation]
    F --> G[Frozen last-week naive predictor]
    G --> H[Output contract validation]
    H --> I[Canonical CSV and metadata / SHA-256]
    I --> J[Stage and rename local run directory]
    J --> K[Analyst / downstream BI consumer]
    C -. stage logs .-> L[Operator]
    E -. safe failure context .-> L
    B -. exit status and elapsed time .-> L
    M[GitHub Actions: synthetic PostgreSQL, tests and lint] -. verifies code .-> C
```

The business target is recorded order-item count across all order statuses, not delivered sales or unconstrained demand. The fixed ten categories and one-week horizon are the approved scope. The source week is the preceding completed Monday-start week in the database purchase-date calendar. Historical replay is not evidence that all records were available at the original forecast date.

**Why batch:** the result is ten numbers once per requested week; no interactive low-latency consumer or continuous ingestion requirement is established. An operator runs the command after the source week is complete. An API, model registry, queue, scheduler and cloud infrastructure would add operational burden without a demonstrated need. A later scheduler may invoke the existing CLI without changing inference. No service uptime or production SLA is claimed.

## Implemented controls and verified evidence

| Control | Implemented behavior | Evidence |
|---|---|---|
| Input/time contract | Strict Monday CLI argument; preceding half-open SQL interval; elapsed week checked in DB session calendar | CLI unit tests and real DB integration boundary records |
| Snapshot consistency | Read-only REPEATABLE READ connection, parameter binding, 10-second connection timeout | Extraction tests; successful real SQL integration (not a concurrent-write isolation experiment) |
| Data quality | Required schema, valid types, unique keys, seven dates, all-category count reconciliation before zero filling | Validation tests and real missing-day/unmatched-product integration tests |
| Model/output | Frozen categories and naive prediction; schema, order, date and integer checks | Predictor regression and artifact tests |
| Publication | Stage both files, rename directory, reject existing destination; handled failure cleanup | Publication tests and CLI rerun/rejection checks |
| Traceability | Input/output hashes, code revision/dirty status, package versions, coverage and timestamps; safe stage logs | Real historical runs; metadata and logging tests |
| CI | Linux, Python 3.14.4, PostgreSQL 16 service, dependency install, lint and CLI smoke | [Successful CI run 48985523518](https://github.com/M-Reyhaneh/customer-intelligence-platform/actions/runs/48985523518) on a6ac4d7: 182 unit/regression and 3 integration tests passed; no deployment |

Local Windows Python 3.14.4 user-reported execution of ff644a8: 182 tests passed, both lint checks passed, real CLI exit 0, invalid date exit 2, existing run exit 1. Historical replay for 2018-08-27: 57 sparse categories, seven source days, 1,192 reconciled items across all categories, ten forecasts totaling 686. Earlier two independent Python API runs had identical input and forecast hashes and CSV bytes; the CLI produced the same forecast hash:

- Input SHA-256: `ea8c1eb368fff884ad893120f0787d087542cbd42ac08e80883e0f8756b6522e`
- Forecast SHA-256: `68fb37835a1a003114f80b5db0cf1ccd407539eede107d336f1d2b7c25c69e82`
- Observed CLI execution: 0.584 seconds, a single local measurement, not a latency benchmark or SLA.

Runtime outputs remain ignored by Git. These observations record historical evidence, not a committed database snapshot or evidence of live reliability.

## Monitoring plan: distinguish blocking checks from future signals

| Signal | Current state / rule | Action and owner |
|---|---|---|
| Run outcome | Implemented CLI exit status and stage logs; nonzero means unsuccessful CLI invocation | Operator inspects logs and destination; do not consume an incomplete/unverified run |
| Source coverage | Implemented: seven source dates, exact window | Block; data owner investigates ingestion or date/calendar mismatch |
| Reconciliation | Implemented: aggregate sum equals independent fact row count | Block; inspect JOIN, dimension integrity, duplicates and upstream load |
| Forecast contract | Implemented: exactly ten rows, fixed categories/order/dates, nonnegative integers | Block; engineer investigates regression |
| Artifact integrity | Hash recorded; manual comparison against metadata supported | Reject mismatched or incomplete artifact; regenerate into a new directory |
| Freshness / ingestion delay | Only completed-week check and coverage implemented; no ingestion watermark | Before live use, require a trusted ETL completion marker for that source interval; block stale/incomplete input |
| Execution duration and availability | Elapsed time logged on success, exit codes available; no persistent metrics or automatic alerts | Future operator/scheduler collects duration, exit code, start/end time and missed-run status; investigate sustained delay or missed weekly deadline |
| Data/prediction drift | Not implemented; compare weekly item totals and category shares against a recent, seasonally appropriate reference, including zero-count frequency | Review persistent material deviations; check coverage, promotions, catalog changes and seasonality before model changes |
| Model error / bias | Historical evaluation exists; live delayed-label monitoring not implemented | After actual target week is complete and verified, join on category and week; calculate MAE, WAPE (undefined if actual total zero), bias, per-category errors and counts; review deterioration |
| Security | Config excluded from Git, sanitized logs, read-only extraction; CI permissions read only | Use a dedicated least-privilege database account and protected secret storage in live deployment; rotate exposed credentials |

Future operating policy requires a business owner to agree on freshness deadlines and acceptable error/cost thresholds before any live run. Suggested review cadence is weekly after labels are available; review sustained changes over multiple weeks, not a single anomalous observation. Do not derive a production alert threshold from this short holdout or assert a validated SLO. No automatic notification, freshness monitor, drift detector, dashboard or retraining job is currently running.

## Model reliability and change policy

Historical pooled results (160 category-weeks per split):

| Split | MAE (items) | RMSE | WAPE (%) | MASE | Signed bias (items) |
|---|---:|---:|---:|---:|---:|
| Validation | 18.1875 | 24.993 | 15.461 | 0.965 | -1.125 |
| Final holdout | 28.65 | 37.791 | 27.260 | 1.466 | +4.2125 |

The final holdout has higher error than validation; this is a risk signal, not proof of concept drift. Temporal seasonality, volume changes and sampling variability may contribute. No post-hoc model reselection or holdout tuning. The naive rule has no fitted parameters to retrain: it updates predictions with the latest verified weekly counts. A persistent error problem would first require data and business diagnosis, then a separately authorized challenger experiment with new temporal validation and an untouched evaluation window. Preserve model decision and historical artifacts. Promotion/rollback must be an explicit versioned decision, not an automatic response to a single drift score.

## Operator recovery runbook

1. Run from a trusted checkout with a new output directory and verified database configuration:
   ```powershell
   olist-forecast --forecast-week 2018-08-27 --output-dir reports/forecasting_runs/review-01 --env-file .env
   ```
2. Check the exit code, last stage, forecast.csv and run_metadata.json. Require ten rows, seven coverage dates, matching request dates and a matching forecast hash. On Windows, `Get-FileHash <run-directory>/forecast.csv` can verify the recorded SHA-256. A matching hash detects accidental mismatch, not malicious modification of both files.
3. Invalid arguments (2): correct the date/path/usage. Existing destination (1): preserve the old run, choose a new name only if a new run is wanted. Configuration failure: verify the setting names and connection without printing secrets.
4. Database failure (1): check connectivity, permissions and service health; retry manually after resolving a transient failure. Coverage or reconciliation failure (1): do not substitute stale data or zero-fill the entire week; investigate data and rerun after correction. Invalid output: investigate code regression; run tests before release.
5. Publication failure or interruption (1/130): inspect the destination before retrying. Handled staging failures are cleaned; abrupt process death or disk failure can leave staging residue or uncertain publication status. Do not delete another active run or overwrite successful artifacts. Preserve evidence and use a new destination after resolution.
6. Retain logs and metadata with outputs according to a future agreed retention policy. For a code regression, return to a known verified code revision, rerun on verified input into a new directory, and compare output. This is manual recovery, not automatic rollback or a recovery-time guarantee.

## Scaling, security and limitations

- Only aggregated rows are transferred to Python; the PostgreSQL scan/join/grouping is the likely growth bottleneck, not the ten-element predictor. At 10x/100x volume, measure EXPLAIN (ANALYZE, BUFFERS) on representative safe data, query timings and resource use before considering indexes, partitioning or preaggregated weekly tables. No scale or throughput claim is measured.
- A connection timeout is not a query timeout. Production hardening may require statement/lock timeouts, bounded retry with backoff for transient failures, an explicit run deadline and durable scheduling.
- The seven-day presence and total equality checks are necessary sanity checks, not proof of complete ingestion, point-in-time source availability or full per-category correctness. Missing rows and duplicate/misattributed rows could offset each other. Historical snapshot and lack of ingestion timestamps limit prospective claims.
- Local same-filesystem rename is not crash-durable (no fsync), a distributed commit or a general race-proof reservation of an empty destination. Concurrent external mutation of destination paths is unsupported. Successful nonempty runs are protected; run directories should be uniquely named and owned by the operator.
- Dependency minimums are not a lockfile; metadata captures observed versions, not a full immutable environment. Git provenance is best effort and a hash cannot recover old source data. SQL is read from a trusted checkout; there is no standalone self-contained wheel deployment.
- CI has tested Linux and local execution has tested Windows, not all platforms. CI uses synthetic data and does not verify the full Olist ingestion process. Branch protection, scheduled jobs, remote alerts, backups and production security review remain unconfigured/unverified.
- No prediction intervals, inventory optimization, business ROI, live service, API, Docker deployment or cloud availability claim. The result is a tested historical batch delivery path.

## P1-3 handoff gate

Functional delivery, local runs, reproducibility, negative paths, CI and the monitoring/recovery design above provide the bounded engineering evidence. The documentation commit still needs CI verification and user review; merge is a separate user-controlled action. P1-4 will review README, demo, architecture narrative, BI connection, limitations and interview readiness without rewriting the model. Do not call P1-3 merged until main actually contains the approved commits.

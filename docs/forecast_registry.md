# Local weekly model registry

Use the editable project with the tracking extra and a local MLflow server
on 127.0.0.1 port 5000. From the repository root run
`python scripts/register_forecast.py` once per intended version.
Each run packages the frozen last-week naive rule with an explicit signature,
synthetic input and its four source dependencies. It does not train, query
PostgreSQL or evaluate the holdout. See [validation results](mlflow_results.md).

Supply ten rows, one per frozen category, with category (string), item_count
(nonnegative int64) and source_week (one Monday, YYYY-MM-DD). The caller must
check completeness and reconcile totals before inference. Predictions repeat
the counts for the following Monday. The rule cannot anticipate sudden changes.

The command loads the registered version in a fresh interpreter, compares all
output values against the existing predictor, and rejects missing categories
and negative counts. Only then does it move the local challenger alias.
A failed check may leave an unverified version. Never promote that version.

Promote only a reviewed release of the approved rule after CI passes and
the contract check succeeds. Review any changed model separately against
the baseline across matching weeks and categories before considering release.
Run `python scripts/register_forecast.py --promote N` with the verified version
number. Record the previous champion printed by the command. Roll back by
repeating it with that previous verified number. First promotion has no
previous version. Aliases are local and do not switch the production batch CLI.

"""Run the real CLI and SQL against an explicitly disposable PostgreSQL database."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import psycopg
import pytest

from forecasting_config import load_db_config
from forecasting_final import SELECTED_CATEGORIES

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("OLIST_RUN_INTEGRATION") != "1",
        reason="Requires an opt-in disposable PostgreSQL database.",
    ),
]

ROOT = Path(__file__).resolve().parents[1]
TEST_DB = "olist_forecast_test"


def connect(config):
    return psycopg.connect(
        host=config.host, port=config.port, dbname=config.dbname,
        user=config.user, password=config.password, connect_timeout=10,
    )


@pytest.fixture
def synthetic_db():
    """Own only a new analytics schema in a dedicated, otherwise empty database."""
    config = load_db_config()
    if config.dbname != TEST_DB:
        pytest.fail(f"Integration tests require database {TEST_DB}.")
    with connect(config) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database(), to_regnamespace('analytics') IS NULL")
            if cur.fetchone() != (TEST_DB, True):
                pytest.fail("Integration database must not contain an analytics schema.")
            cur.execute("CREATE SCHEMA analytics")
            cur.execute("""
                CREATE TABLE analytics.fact_orders (order_purchase_date date NOT NULL)
            """)
            cur.execute("""
                CREATE TABLE analytics.dim_products (
                    product_id text PRIMARY KEY,
                    product_category_name_display text NOT NULL
                )
            """)
            cur.execute("""
                CREATE TABLE analytics.fact_order_items (
                    product_id text NOT NULL, order_purchase_date date NOT NULL
                )
            """)
            cur.execute("""
                INSERT INTO analytics.fact_orders
                SELECT DATE '2018-08-20' + i FROM generate_series(0, 6) AS t(i)
            """)
            cur.execute("""
                INSERT INTO analytics.dim_products VALUES
                ('a', 'bed_bath_table'), ('b', 'furniture_decor'), ('c', 'other')
            """)
            cur.execute("""
                INSERT INTO analytics.fact_order_items VALUES
                ('a', '2018-08-20'), ('a', '2018-08-26'),
                ('b', '2018-08-24'), ('c', '2018-08-23'),
                ('a', '2018-08-19'), ('a', '2018-08-27')
            """)
    try:
        yield config
    finally:
        with connect(config) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    DROP TABLE analytics.fact_order_items,
                        analytics.fact_orders, analytics.dim_products
                """)
                cur.execute("DROP SCHEMA analytics")


def run_cli(output_dir):
    return subprocess.run(
        [
            sys.executable, "-m", "forecasting_cli",
            "--forecast-week", "2018-08-27",
            "--repo-root", str(ROOT),
            "--output-dir", str(output_dir),
        ],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False,
    )


def test_real_postgres_cli_and_reproducibility(synthetic_db, tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    for output in (first, second):
        result = run_cli(output)
        assert result.returncode == 0, result.stderr
        assert "coverage_days=7 reconciled_items=4" in result.stderr
        assert "forecast_rows=10" in result.stderr
        assert "Run succeeded" in result.stderr
        assert synthetic_db.password not in result.stderr
        assert {p.name for p in output.iterdir()} == {
            "forecast.csv", "run_metadata.json"
        }

    forecast = pd.read_csv(first / "forecast.csv")
    assert forecast["category"].tolist() == list(SELECTED_CATEGORIES)
    assert forecast["prediction"].tolist() == [2, 0, 1, 0, 0, 0, 0, 0, 0, 0]
    assert forecast["source_week"].eq("2018-08-20").all()
    assert forecast["forecast_week"].eq("2018-08-27").all()
    assert forecast["model"].eq("naive").all()

    payload = (first / "forecast.csv").read_bytes()
    meta = json.loads((first / "run_metadata.json").read_text(encoding="utf-8"))
    repeat = json.loads((second / "run_metadata.json").read_text(encoding="utf-8"))
    assert meta["reconciled_item_count"] == 4
    assert len(meta["coverage_dates"]) == 7
    assert meta["forecast_rows"] == 10
    assert meta["forecast_sha256"] == hashlib.sha256(payload).hexdigest()
    assert meta["input_sha256"] == repeat["input_sha256"]
    assert meta["forecast_sha256"] == repeat["forecast_sha256"]
    assert payload == (second / "forecast.csv").read_bytes()

    duplicate = run_cli(first)
    assert duplicate.returncode == 1
    assert "already exists" in duplicate.stderr
    assert (first / "forecast.csv").read_bytes() == payload


@pytest.mark.parametrize(
    "defect",
    ["missing_coverage", "unmatched_product"],
)
def test_real_database_defects_prevent_publication(synthetic_db, tmp_path, defect):
    with connect(synthetic_db) as conn:
        with conn.cursor() as cur:
            if defect == "missing_coverage":
                cur.execute("""
                    DELETE FROM analytics.fact_orders
                    WHERE order_purchase_date = DATE '2018-08-22'
                """)
            else:
                cur.execute("""
                    INSERT INTO analytics.fact_order_items
                    VALUES ('unknown-product', '2018-08-22')
                """)

    output = tmp_path / "failed"
    result = run_cli(output)
    assert result.returncode == 1, result.stderr
    assert "stage=validation" in result.stderr
    assert "stage=prediction" not in result.stderr
    assert "Run succeeded" not in result.stderr
    assert not output.exists()
    assert list(tmp_path.iterdir()) == []

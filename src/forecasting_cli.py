"""Command-line entry point for historical weekly batch forecasts."""

import argparse
import logging
from datetime import date, timedelta
from pathlib import Path
from time import perf_counter

from forecasting_db import DatabaseExtractionError
from forecasting_pipeline import run_batch_forecast

logger = logging.getLogger(__name__)


def monday_date(value: str) -> date:
    """Accept only an explicit ISO Monday with a representable prior week."""
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value or parsed.weekday() != 0:
            raise ValueError
        _ = parsed - timedelta(days=7)
    except (ValueError, OverflowError):
        raise argparse.ArgumentTypeError(
            "Expected a Monday in YYYY-MM-DD format with a valid preceding week."
        ) from None
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="olist-forecast",
        description="Generate a historical one-week naive Olist forecast.",
        allow_abbrev=False,
    )
    parser.add_argument("--forecast-week", required=True, type=monday_date)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument(
        "--repo-root", type=Path, default=Path.cwd(),
        help="Trusted repository checkout containing sql/ (default: current directory).",
    )
    parser.add_argument(
        "--env-file", type=Path,
        help="Optional dotenv file; process environment overrides its settings.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Return 0 on success, 1 on runtime failure; argparse uses 2 for bad usage."""
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    started = perf_counter()
    try:
        run_batch_forecast(
            forecast_week=args.forecast_week,
            output_dir=args.output_dir,
            repo_root=args.repo_root,
            env_file=args.env_file,
        )
    except FileExistsError:
        logger.error("Run directory already exists; choose a new directory.")
        return 1
    except DatabaseExtractionError:
        logger.error("Database extraction failed; inspect the preceding stage logs.")
        return 1
    except ValueError:
        logger.error("Invalid configuration, source data or forecast; inspect the preceding stage.")
        return 1
    except OSError:
        logger.error("Filesystem operation failed; inspect the preceding stage.")
        return 1
    except KeyboardInterrupt:
        logger.error("Run interrupted.")
        return 130
    except Exception:  # noqa: BLE001 - sanitize unexpected errors at the CLI boundary.
        logger.error("Unexpected batch failure; inspect the preceding stage.")
        return 1

    logger.info("Run succeeded duration_seconds=%.3f", perf_counter() - started)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

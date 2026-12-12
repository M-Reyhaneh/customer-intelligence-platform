"""Load database settings without changing the process environment."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

REQUIRED_DB_KEYS = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")


@dataclass(frozen=True)
class DatabaseConfig:
    """Connection settings; do not serialize or log the password."""

    host: str
    port: int
    dbname: str
    user: str
    password: str = field(repr=False)


def load_db_config(env_file: Path | None = None) -> DatabaseConfig:
    """Read an explicit dotenv file, then apply process-environment overrides."""
    values: dict[str, str | None] = {}
    if env_file is not None:
        if not env_file.is_file():
            raise ValueError("Requested environment file does not exist.")
        values.update(dotenv_values(env_file, interpolate=False))

    for key in REQUIRED_DB_KEYS:
        if key in os.environ:
            values[key] = os.environ[key]

    missing = [key for key in REQUIRED_DB_KEYS if not (values.get(key) or "").strip()]
    if missing:
        raise ValueError(f"Missing database settings: {', '.join(missing)}")

    try:
        port = int(values["DB_PORT"])
    except ValueError:
        raise ValueError("DB_PORT must be an integer from 1 to 65535.") from None
    if not 1 <= port <= 65535:
        raise ValueError("DB_PORT must be an integer from 1 to 65535.")

    return DatabaseConfig(
        host=values["DB_HOST"],
        port=port,
        dbname=values["DB_NAME"],
        user=values["DB_USER"],
        password=values["DB_PASSWORD"],
    )

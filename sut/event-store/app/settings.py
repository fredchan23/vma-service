"""Event store settings. Everything comes from environment variables (REQ-OPS-02)."""

import os
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Settings:
    database_url: str
    log_level: str = "INFO"
    db_connect_timeout_s: int = 2


@lru_cache
def get_settings() -> Settings:
    # DATABASE_URL has no default on purpose: a misconfigured container should fail at
    # startup, not run against a guessed database.
    database_url = os.environ["DATABASE_URL"]
    return Settings(
        database_url=database_url,
        log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        db_connect_timeout_s=int(os.environ.get("DB_CONNECT_TIMEOUT_S", "2")),
    )

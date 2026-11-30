"""Analytics service settings. Everything comes from environment variables (REQ-OPS-02).

Only the settings used so far are defined; the rest (STORE_URL, MAX_UPLOAD_MB,
PER_FRAME_DELAY_MS, MAX_CONCURRENT_JOBS, retry values, FAULTS) arrive with the tasks that use them.
"""

import os
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Settings:
    database_url: str
    log_level: str = "INFO"
    db_connect_timeout_s: int = 2
    upload_dir: str = "/tmp/vma-uploads"  # noqa: S108 - container-local scratch space


@lru_cache
def get_settings() -> Settings:
    # DATABASE_URL has no default on purpose: a misconfigured container should fail at
    # startup, not run against a guessed database.
    return Settings(
        database_url=os.environ["DATABASE_URL"],
        log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        db_connect_timeout_s=int(os.environ.get("DB_CONNECT_TIMEOUT_S", "2")),
        upload_dir=os.environ.get("UPLOAD_DIR", "/tmp/vma-uploads"),  # noqa: S108
    )

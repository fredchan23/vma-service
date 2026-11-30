"""Analytics service settings. Everything comes from environment variables (REQ-OPS-02).

Only the settings used so far are defined; FAULTS arrives with the task that uses it.
"""

import os
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Settings:
    database_url: str
    store_url: str = "http://event-store:8001"
    log_level: str = "INFO"
    db_connect_timeout_s: int = 2
    store_timeout_s: float = 5.0
    upload_dir: str = "/tmp/vma-uploads"  # noqa: S108 - container-local scratch space
    per_frame_delay_ms: int = 0
    max_concurrent_jobs: int = 4
    max_upload_mb: int = 50
    store_retries: int = 3
    store_backoff_base_s: float = 1.0

    @property
    def max_upload_bytes(self) -> int:
        """MAX_UPLOAD_MB read as MiB (1024 * 1024 bytes)."""
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    # DATABASE_URL has no default on purpose: a misconfigured container should fail at
    # startup, not run against a guessed database.
    return Settings(
        database_url=os.environ["DATABASE_URL"],
        store_url=os.environ.get("STORE_URL", "http://event-store:8001").rstrip("/"),
        log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        db_connect_timeout_s=int(os.environ.get("DB_CONNECT_TIMEOUT_S", "2")),
        store_timeout_s=float(os.environ.get("STORE_TIMEOUT_S", "5")),
        upload_dir=os.environ.get("UPLOAD_DIR", "/tmp/vma-uploads"),  # noqa: S108
        per_frame_delay_ms=int(os.environ.get("PER_FRAME_DELAY_MS", "0")),
        max_concurrent_jobs=int(os.environ.get("MAX_CONCURRENT_JOBS", "4")),
        max_upload_mb=int(os.environ.get("MAX_UPLOAD_MB", "50")),
        store_retries=int(os.environ.get("STORE_RETRIES", "3")),
        store_backoff_base_s=float(os.environ.get("STORE_BACKOFF_BASE_S", "1")),
    )

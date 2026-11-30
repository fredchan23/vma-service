"""Event store service (internal). Skeleton: health check only; endpoints arrive in task 2.1."""

import logging

import psycopg
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.logging import setup_logging
from app.settings import get_settings

settings = get_settings()
setup_logging(settings.log_level)
log = logging.getLogger("event-store")

app = FastAPI(title="Event Store", version="0.1.0")


@app.get("/health")
def health() -> JSONResponse:
    """Liveness plus database reachability (REQ-OPS-01)."""
    try:
        with psycopg.connect(
            settings.database_url, connect_timeout=settings.db_connect_timeout_s
        ) as conn:
            conn.execute("SELECT 1")
    except psycopg.Error as exc:
        log.warning("health check failed: database unreachable", extra={"error": str(exc)})
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "code": "DATABASE_UNAVAILABLE",
                    "message": "Database is unreachable.",
                }
            },
        )
    return JSONResponse(status_code=200, content={"status": "ok", "database": "ok"})

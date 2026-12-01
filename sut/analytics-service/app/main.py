"""Analytics service (public entry point): job upload, status and results."""

import logging
from contextlib import asynccontextmanager

import cv2
import psycopg
from fastapi import FastAPI
from fastapi.responses import JSONResponse, PlainTextResponse

from app import faults, jobs_repo
from app.errors import install_error_handlers
from app.logging import setup_logging
from app.metrics import CONTENT_TYPE, METRICS, MetricsMiddleware
from app.routes import router
from app.settings import get_settings
from app.ui import router as ui_router
from app.upload_limit import UploadLimitMiddleware

settings = get_settings()
setup_logging(settings.log_level)
log = logging.getLogger("analytics-service")

# An unknown FAULTS name raises here, at import, so the container exits instead of starting
# as an unintended build (REQ-FLT-01).
if faults.active():
    log.warning("planted faults are ENABLED", extra={"faults": sorted(faults.active())})

# Determinism (REQ-DET-08): a single OpenCV thread so results do not depend on core count.
cv2.setNumThreads(1)
log.info(
    "opencv configured",
    extra={"opencv_version": cv2.__version__, "threads": cv2.getNumThreads()},
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """On startup, fail jobs a previous run left `processing` (REQ-ERR-08).

    If the database cannot be reached the service still starts, so /health can answer 503; the
    interrupted jobs then wait for the next restart (REQ-ERR-09 accepts that).
    """
    try:
        swept = jobs_repo.sweep_interrupted()
    except psycopg.Error as exc:
        log.warning("startup sweep skipped: database unreachable", extra={"error": str(exc)})
    else:
        log.info("startup sweep done", extra={"interrupted_jobs": swept})
    yield


app = FastAPI(title="Analytics Service", version="0.2.0", lifespan=lifespan)
install_error_handlers(app)
app.add_middleware(UploadLimitMiddleware, path="/v1/jobs")
app.add_middleware(MetricsMiddleware)  # added last, so outermost: it also sees the 413s
app.include_router(router)
app.include_router(ui_router)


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


@app.get("/metrics", include_in_schema=False)
def metrics() -> PlainTextResponse:
    """Prometheus text exposition (REQ-OPS-04)."""
    return PlainTextResponse(METRICS.render(), media_type=CONTENT_TYPE)

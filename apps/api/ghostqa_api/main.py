"""The GhostQA API.  Run:  uvicorn ghostqa_api.main:app --reload"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from ghostqa_api import events
from ghostqa_api.config import get_settings
from ghostqa_api.db import get_engine, session_factory
from ghostqa_api.queue import get_redis
from ghostqa_api.routes import router
from ghostqa_api.runs import FAILED, Reaper


@asynccontextmanager
async def lifespan(app: FastAPI):
    reaper = None
    if os.environ.get("GHOSTQA_DISABLE_REAPER") != "1":
        settings = get_settings()

        def announce(run_id):
            events.publish(get_redis(), run_id, "status", {"status": FAILED, "reason": "worker_lost"})

        reaper = Reaper(session_factory(), settings.stale_after_s, on_reap=announce)
        reaper.start()
    yield
    if reaper:
        reaper.stop()


app = FastAPI(
    title="GhostQA API",
    version="0.1.0",
    description="Start scans, follow them live, and read findings.",
    lifespan=lifespan,
)
app.include_router(router)


@app.get("/health", tags=["meta"])
def health():
    checks = {}
    try:
        with get_engine().connect() as conn:
            conn.execute(text("select 1"))
        checks["database"] = "ok"
    except Exception as e:
        checks["database"] = f"error: {type(e).__name__}"
    try:
        get_redis().ping()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error: {type(e).__name__}"
    return {"status": "ok" if all(v == "ok" for v in checks.values()) else "degraded", **checks}

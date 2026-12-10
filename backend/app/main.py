"""GrowthPilot AI — FastAPI application."""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import agents, analytics, campaigns, growth, knowledge, system
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger("growthpilot")

app = FastAPI(
    title="GrowthPilot AI API",
    version="1.0.0",
    description=(
        "Autonomous AI growth experimentation platform (portfolio project). "
        "All campaign data is synthetic and all experiment execution is simulated — "
        "the API never connects to ad accounts or spends money."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-Request-ID"],
)


@app.middleware("http")
async def request_logging(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    start = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = rid
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path != "/api/health":
        logger.info("%s %s -> %s (%.0f ms) rid=%s", request.method, request.url.path, response.status_code, ms, rid)
    return response


register_error_handlers(app)
for r in (system.router, campaigns.router, analytics.router, agents.router, growth.hyp_router, growth.exp_router,
          knowledge.router):
    app.include_router(r)


@app.get("/", include_in_schema=False)
def root():
    return {"name": "GrowthPilot AI API", "docs": "/docs", "health": "/api/health"}

"""FastAPI application factory."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from logpulse import __version__
from logpulse.api.routes import (
    advisor,
    agents,
    analytics,
    correlation,
    datasets,
    detection,
    health,
    prediction,
    rca,
)
from logpulse.config import Settings, get_settings

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="LogPulse API",
        version=__version__,
        description="Predictive incident intelligence over historical application and infrastructure logs.",
    )
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": "invalid_request", "detail": exc.errors()},
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error")
        return JSONResponse(status_code=500, content={"error": "internal_error", "detail": str(exc)})

    app.include_router(health.router, prefix="/api")
    app.include_router(datasets.router, prefix="/api")
    app.include_router(analytics.router, prefix="/api")
    app.include_router(detection.router, prefix="/api")
    app.include_router(correlation.router, prefix="/api")
    app.include_router(prediction.router, prefix="/api")
    app.include_router(rca.router, prefix="/api")
    app.include_router(advisor.router, prefix="/api")
    app.include_router(agents.router, prefix="/api")
    return app

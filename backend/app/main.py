"""FastAPI application entry point for LedgerLens."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.database as database
from app.api.expected_payments import router as expected_payments_router
from app.api.imports import router as imports_router
from app.api.reconciliation import router as reconciliation_router
from app.api.transactions import router as transactions_router

APP_VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize application resources on startup and dispose engine on shutdown."""
    database.init_db()
    try:
        yield
    finally:
        database.engine.dispose()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="LedgerLens API",
        description="AI-assisted financial operations and payment reconciliation API.",
        version=APP_VERSION,
        lifespan=lifespan,
    )

    allowed_origins_raw = os.getenv("CORS_ORIGINS", "http://localhost:5173")
    allowed_origins = [
        origin.strip() for origin in allowed_origins_raw.split(",") if origin.strip()
    ]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

    app.include_router(imports_router)
    app.include_router(transactions_router)
    app.include_router(expected_payments_router)
    app.include_router(reconciliation_router)

    @app.get("/health", tags=["system"])
    def health_check() -> dict[str, str]:
        """Return service health status."""
        return {"status": "ok", "service": "ledgerlens-api", "version": APP_VERSION}

    return app


app = create_app()

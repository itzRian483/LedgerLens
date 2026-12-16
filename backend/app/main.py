"""FastAPI application entry point for LedgerLens."""

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

APP_VERSION = "0.1.0"


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="LedgerLens API",
        description="AI-assisted financial operations and payment reconciliation API.",
        version=APP_VERSION,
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

    @app.get("/health", tags=["system"])
    def health_check() -> dict[str, str]:
        """Return service health status."""
        return {"status": "ok", "service": "ledgerlens-api", "version": APP_VERSION}

    return app


app = create_app()

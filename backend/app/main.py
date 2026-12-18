"""NetraGraph – FastAPI application factory.

Registers all routers, middleware, error handlers and startup logic.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from app.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Lifespan (startup / shutdown)
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Run startup tasks; yield; run shutdown tasks."""
    settings = get_settings()
    configure_logging(settings.APP_ENV)

    log = structlog.get_logger("startup")
    log.info("NetraGraph backend starting", env=settings.APP_ENV)

    # Ensure MinIO buckets exist
    try:
        from app.storage.minio_client import ensure_buckets

        ensure_buckets()
        log.info("MinIO buckets ready")
    except Exception as exc:  # noqa: BLE001
        log.warning("MinIO bucket setup failed (will retry)", error=str(exc))

    # Ensure Neo4j constraints (idempotent)
    try:
        from app.neo.client import ensure_constraints

        ensure_constraints()
        log.info("Neo4j constraints ready")
    except Exception as exc:  # noqa: BLE001
        log.warning("Neo4j constraint setup failed (will retry)", error=str(exc))

    # Seed reference configuration idempotently (§6.6)
    try:
        from app.core.seed import seed_reference_config
        from app.db.session import SessionLocal

        with SessionLocal() as session:
            seed_reference_config(session)
        log.info("Reference configuration seeded")
    except Exception as exc:  # noqa: BLE001
        log.warning("Reference config seed skipped/failed", error=str(exc))

    # Generate a setup token if no admin exists yet
    _maybe_print_setup_token(settings, log)

    log.info("NetraGraph backend ready")
    yield
    log.info("NetraGraph backend shutting down")


def _maybe_print_setup_token(settings: object, log: object) -> None:
    """Generate and print the setup token if no administrator exists."""
    try:
        from sqlalchemy import text

        from app.core.setup_state import get_setup_token
        from app.db.session import SessionLocal

        with SessionLocal() as session:
            count = session.execute(
                text("SELECT COUNT(*) FROM users WHERE role = 'administrator' AND is_active = true")
            ).scalar()
            if count == 0:
                token = get_setup_token()
                # noqa – intentional plain print so it appears in docker logs
                print(
                    f"\n{'='*60}\nSETUP TOKEN: {token}\nVisit /setup to complete first-run configuration.\n{'='*60}\n",
                    flush=True,
                )
    except Exception:  # noqa: BLE001
        # DB not migrated yet or first run; that's fine.
        pass


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title="NetraGraph",
        description="Criminal Network Intelligence Platform",
        version="0.1.0",
        docs_url="/api/docs" if settings.ENABLE_DOCS else None,
        redoc_url="/api/redoc" if settings.ENABLE_DOCS else None,
        openapi_url="/api/openapi.json" if settings.ENABLE_DOCS else None,
        lifespan=lifespan,
    )

    # --- Rate limiting ---
    rate_limit = "120/minute" if settings.APP_ENV == "production" else "2000/minute"
    limiter = Limiter(key_func=get_remote_address, default_limits=[rate_limit])
    app.state.limiter = limiter

    @app.exception_handler(RateLimitExceeded)
    async def _rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content={
                "error": {
                    "code": "RATE_LIMITED",
                    "message": "Too many requests. Please slow down.",
                }
            },
        )

    app.add_middleware(SlowAPIMiddleware)

    # --- CORS ---
    is_prod = settings.APP_ENV == "production"
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"] if is_prod else ["*"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"] if is_prod else ["*"],
    )

    # --- Request-ID & Security Headers middleware ---
    @app.middleware("http")
    async def add_request_id(request: Request, call_next: object) -> Response:
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        response: Response = await call_next(request)  # type: ignore[misc]
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "connect-src 'self'"
        )
        proto = request.headers.get("x-forwarded-proto", request.url.scheme)
        if proto == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    # --- Error handlers ---
    register_error_handlers(app)

    # --- Routers ---
    _register_routers(app)

    return app


def _register_routers(app: FastAPI) -> None:
    """Register all API routers with the /api prefix."""
    from app.routers import health  # always present

    app.include_router(health.router, prefix="/api")

    # Remaining routers are stubs; they will be filled in later milestones.
    _stub_routers = [
        "auth",
        "setup",
        "users",
        "org_units",
        "branches",
        "config",
        "persons",
        "duplicates",
        "cases",
        "tasks",
        "evidence",
        "graph",
        "analytics",
        "finance",
        "hotspots",
        "search",
        "alerts",
        "access_requests",
        "notifications",
        "imports",
        "reports",
        "chat",
        "audit",
        "dashboard",
        "stream",
    ]
    for name in _stub_routers:
        try:
            import importlib

            mod = importlib.import_module(f"app.routers.{name}")
            app.include_router(mod.router, prefix="/api")
        except (ImportError, AttributeError):
            pass  # stub not yet wired – skip gracefully


# ---------------------------------------------------------------------------
# ASGI entry point
# ---------------------------------------------------------------------------

app = create_app()

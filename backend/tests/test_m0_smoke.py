"""M-0 smoke test – imports the FastAPI app without errors."""

from __future__ import annotations


def test_app_importable() -> None:
    """The FastAPI app must import without raising exceptions."""
    # This will fail if config is missing required env vars,
    # so we patch them before importing.
    import os

    os.environ.setdefault("SECRET_KEY", "x" * 64)
    os.environ.setdefault("NEO4J_PASSWORD", "test")
    os.environ.setdefault("MINIO_ACCESS_KEY", "minio")
    os.environ.setdefault("MINIO_SECRET_KEY", "miniotest")

    from app.main import app  # noqa: F401

    assert app.title == "NetraGraph"


def test_health_router_registered() -> None:
    """The /api/health/live route must be registered."""
    import os

    os.environ.setdefault("SECRET_KEY", "x" * 64)
    os.environ.setdefault("NEO4J_PASSWORD", "test")
    os.environ.setdefault("MINIO_ACCESS_KEY", "minio")
    os.environ.setdefault("MINIO_SECRET_KEY", "miniotest")

    from app.main import app

    routes = [r.path for r in app.routes]  # type: ignore[attr-defined]
    assert "/api/health/live" in routes
    assert "/api/health" in routes

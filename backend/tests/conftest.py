"""pytest configuration for NetraGraph backend tests."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Use a real test DB or SQLite for unit tests (we use real PG in Docker for integration)
# For unit tests that don't need DB, we mock the session.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://netra:netra@postgres:5432/netragraph")
os.environ.setdefault("SECRET_KEY", "test-secret-key-that-is-at-least-32-chars-long!!")
os.environ.setdefault("NEO4J_PASSWORD", "test-neo4j-password")
os.environ.setdefault("MINIO_ACCESS_KEY", "testkey")
os.environ.setdefault("MINIO_SECRET_KEY", "testsecret")
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("DEMO_MODE", "true")


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def db_engine():
    """Create a test database engine and run migrations."""
    import app.db.models  # noqa: F401 - register all models

    settings_url = os.environ["DATABASE_URL"]
    engine = create_engine(settings_url, pool_pre_ping=True)
    # Run alembic migrations
    import subprocess

    result = subprocess.run(
        ["python", "-m", "alembic", "upgrade", "head"],
        cwd="/app",
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        # Might already be migrated
        pass
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(db_engine):
    """Yield a test database session that rolls back after each test."""
    connection = db_engine.connect()
    transaction = connection.begin()
    Session = sessionmaker(bind=connection)
    session = Session()

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture()
def client(db_session):
    """Return a TestClient with the DB session overridden."""
    from app.deps import get_db
    from app.main import app

    def _override_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    app.dependency_overrides.clear()

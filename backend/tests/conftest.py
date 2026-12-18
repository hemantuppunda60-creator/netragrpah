"""pytest configuration for NetraGraph backend tests."""

from __future__ import annotations

import os
import subprocess

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# Use an isolated test database so tests never touch or depend on dev data.
_BASE_DB_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://netra:netra@postgres:5432/netragraph"
)
_TEST_DB_URL = _BASE_DB_URL.rsplit("/", 1)[0] + "/netragraph_test"
os.environ["DATABASE_URL"] = _TEST_DB_URL
_BASE_REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
_TEST_REDIS_URL = _BASE_REDIS_URL.rsplit("/", 1)[0] + "/15"
os.environ["REDIS_URL"] = _TEST_REDIS_URL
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
    """Create an isolated test database and run migrations."""
    import redis

    import app.db.models  # noqa: F401 - register all models

    # Clean only the isolated test Redis DB (db 15) at the start of each test run.
    try:
        r_test = redis.from_url(_TEST_REDIS_URL)
        r_test.flushdb()
        r_test.close()
    except Exception:
        pass

    # Recreate netragraph_test cleanly once per test session
    admin_engine = create_engine(_BASE_DB_URL, isolation_level="AUTOCOMMIT", pool_pre_ping=True)
    with admin_engine.connect() as conn:
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = 'netragraph_test' AND pid <> pg_backend_pid()"
            )
        )
        conn.execute(text("DROP DATABASE IF EXISTS netragraph_test"))
        conn.execute(text("CREATE DATABASE netragraph_test"))
    admin_engine.dispose()

    engine = create_engine(_TEST_DB_URL, pool_pre_ping=True)
    subprocess.run(
        ["python", "-m", "alembic", "upgrade", "head"],
        cwd="/app",
        check=True,
        capture_output=True,
        text=True,
    )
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
    if transaction.is_active:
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

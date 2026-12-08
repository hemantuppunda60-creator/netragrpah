"""NetraGraph backend – pydantic-settings configuration.

All environment variables from spec §5.2 are defined here.
Validation happens at startup; a missing required variable raises an error
before any service connection is attempted.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    @model_validator(mode="before")
    @classmethod
    def _load_docker_secrets(cls, data: Any) -> Any:
        """Support Docker secret *_FILE variants for sensitive configuration."""
        if not isinstance(data, dict):
            return data
        import os

        for key in (
            "SECRET_KEY",
            "FIELD_ENCRYPTION_KEY",
            "DATABASE_URL",
            "NEO4J_PASSWORD",
            "MINIO_ACCESS_KEY",
            "MINIO_SECRET_KEY",
            "SETUP_TOKEN",
            "LLM_API_KEY",
        ):
            if not data.get(key):
                file_path = os.environ.get(f"{key}_FILE") or data.get(f"{key}_FILE")
                if file_path and Path(str(file_path)).is_file():
                    data[key] = Path(str(file_path)).read_text(encoding="utf-8").strip()
        return data

    # ----- Application -----
    APP_ENV: str = Field(default="development")
    SECRET_KEY: str = Field(...)  # required
    ACCESS_TOKEN_MINUTES: int = Field(default=15)
    REFRESH_TOKEN_HOURS: int = Field(default=8)

    # ----- PostgreSQL -----
    DATABASE_URL: str = Field(default="postgresql+psycopg://netra:netra@postgres:5432/netragraph")

    # ----- MongoDB -----
    MONGO_URL: str = Field(default="mongodb://mongo:27017")
    MONGO_DB: str = Field(default="netragraph")

    # ----- Neo4j -----
    NEO4J_URI: str = Field(default="bolt://neo4j:7687")
    NEO4J_USER: str = Field(default="neo4j")
    NEO4J_PASSWORD: str = Field(...)  # required

    # ----- MinIO -----
    MINIO_ENDPOINT: str = Field(default="minio:9000")
    MINIO_ACCESS_KEY: str = Field(...)  # required
    MINIO_SECRET_KEY: str = Field(...)  # required
    MINIO_SECURE: bool = Field(default=False)
    MINIO_BUCKET_EVIDENCE: str = Field(default="evidence")
    MINIO_BUCKET_REPORTS: str = Field(default="reports")
    MINIO_BUCKET_IMPORTS: str = Field(default="imports")

    # ----- Redis -----
    REDIS_URL: str = Field(default="redis://redis:6379/0")

    # ----- CORS -----
    CORS_ORIGINS: str = Field(default="http://localhost:8080")

    @property
    def cors_origins_list(self) -> list[str]:
        """Return CORS_ORIGINS as a list."""
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    # ----- API docs -----
    ENABLE_DOCS: bool = Field(default=True)

    # ----- Demo mode -----
    DEMO_MODE: bool = Field(default=False)

    # ----- Setup token -----
    SETUP_TOKEN: str = Field(default="")

    # ----- Timezone -----
    DEFAULT_TIMEZONE: str = Field(default="Asia/Kolkata")

    # ----- LLM (optional) -----
    LLM_BASE_URL: str = Field(default="")
    LLM_API_KEY: str = Field(default="")
    LLM_MODEL: str = Field(default="")

    @property
    def llm_enabled(self) -> bool:
        return bool(self.LLM_BASE_URL)

    # ----- OCR -----
    TESSERACT_LANGS: str = Field(default="eng")

    # ----- Workers -----
    WORKER_CONCURRENCY: int = Field(default=2)

    # ----- Gateway -----
    GATEWAY_PORT: int = Field(default=8080)

    @field_validator("APP_ENV")
    @classmethod
    def _validate_app_env(cls, v: str) -> str:
        if v not in ("development", "production"):
            raise ValueError("APP_ENV must be 'development' or 'production'")
        return v

    @field_validator("SECRET_KEY")
    @classmethod
    def _validate_secret_key(cls, v: str, info: object) -> str:
        # In production, refuse weak secrets

        app_env = getattr(info, "data", {}).get("APP_ENV", "development")
        if app_env == "production" and len(v) < 64:
            raise ValueError("SECRET_KEY must be at least 64 characters in production")
        return v

    @field_validator("CORS_ORIGINS")
    @classmethod
    def _validate_cors_origins(cls, v: str, info: object) -> str:
        app_env = getattr(info, "data", {}).get("APP_ENV", "development")
        if app_env == "production" and "*" in v:
            raise ValueError("CORS_ORIGINS cannot contain wildcard '*' in production")
        return v


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached Settings singleton."""
    return Settings()  # type: ignore[call-arg]

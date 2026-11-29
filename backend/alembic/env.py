"""Alembic environment configuration for NetraGraph."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# Import the SQLAlchemy Base so models are registered for autogenerate.
# In M-0 the models module is empty; it will be populated from M-1.
from app.db.base import Base  # noqa: F401
from app.config import Settings

# Alembic Config object (gives access to alembic.ini values)
config = context.config

# Override the sqlalchemy.url from our Settings (reads DATABASE_URL env var)
_settings = Settings()  # type: ignore[call-arg]
config.set_main_option("sqlalchemy.url", _settings.DATABASE_URL)

# Set up Python logging from alembic.ini [loggers] section
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (no live DB connection)."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode (live DB connection)."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

from sqlalchemy import create_engine

from alembic import context
from app import models  # noqa: F401  (importing registers the tables)
from app.config import DATABASE_URL, MIGRATION_DATABASE_URL
from app.db import Base, engine, engine_options
from app.migration_filter import include_object

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=MIGRATION_DATABASE_URL or DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Use MIGRATION_DATABASE_URL (a direct, non-pooled connection) when it is set.
    if MIGRATION_DATABASE_URL:
        migration_engine = create_engine(
            MIGRATION_DATABASE_URL, **engine_options(MIGRATION_DATABASE_URL)
        )
    else:
        migration_engine = engine
    with migration_engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

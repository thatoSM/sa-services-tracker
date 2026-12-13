from alembic import context
from app import models  # noqa: F401  (importing registers the tables)
from app.config import DATABASE_URL
from app.db import Base, engine

target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    """Ignore tables that PostGIS creates for itself, so autogenerate never touches them."""
    return not (type_ == "table" and name == "spatial_ref_sys")


def run_migrations_offline() -> None:
    context.configure(
        url=DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    with engine.connect() as connection:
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

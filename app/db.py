from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import DATABASE_URL


def engine_options(url: str) -> dict:
    """Connection settings that suit where the database lives."""
    if url.startswith("sqlite"):
        return {"connect_args": {"check_same_thread": False}}
    options: dict = {
        # A hosted database such as Neon closes idle connections (it can also scale to zero), so
        # test a connection before using it and replace old ones. This avoids "connection closed".
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }
    host = url.split("@")[-1].split("/")[0]
    if "-pooler" in host:
        # Neon's pooled address (PgBouncer, transaction mode) cannot keep server-side prepared
        # statements, so tell psycopg not to make them.
        options["connect_args"] = {"prepare_threshold": None}
    return options


engine = create_engine(DATABASE_URL, **engine_options(DATABASE_URL))
SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    """Parent class every table model inherits from."""

import os

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from alembic import command

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not set, so no Postgres to test against"
)


def test_postgis_is_installed():
    with create_engine(TEST_DATABASE_URL).connect() as connection:
        assert connection.execute(text("SELECT PostGIS_Version()")).scalar()


def test_migration_builds_all_tables_on_postgres(monkeypatch):
    engine = create_engine(TEST_DATABASE_URL)
    monkeypatch.setattr("app.db.engine", engine)
    command.upgrade(Config("alembic.ini"), "head")

    tables = set(inspect(engine).get_table_names())
    assert {"areas", "services", "incidents", "incident_updates", "reports"} <= tables

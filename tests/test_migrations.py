from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command


def test_migration_builds_all_tables(tmp_path, monkeypatch):
    db_url = f"sqlite:///{tmp_path / 'm.db'}"
    monkeypatch.setattr("app.db.engine", create_engine(db_url))
    command.upgrade(Config("alembic.ini"), "head")

    tables = set(inspect(create_engine(db_url)).get_table_names())
    assert {"areas", "services", "incidents", "incident_updates", "reports"} <= tables

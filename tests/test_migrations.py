from alembic.config import Config
from sqlalchemy import inspect, text

from alembic import command

TABLES = {"areas", "services", "incidents", "incident_updates", "reports"}


def upgrade(engine, monkeypatch, revision):
    # env.py reads app.db.engine when it runs, so point it at the test database.
    monkeypatch.setattr("app.db.engine", engine)
    command.upgrade(Config("alembic.ini"), revision)


def test_migrations_build_all_tables_and_spatial_indexes(clean_db, monkeypatch):
    upgrade(clean_db, monkeypatch, "head")

    inspector = inspect(clean_db)
    assert TABLES <= set(inspector.get_table_names())
    assert "idx_reports_location" in {i["name"] for i in inspector.get_indexes("reports")}
    assert "idx_areas_location" in {i["name"] for i in inspector.get_indexes("areas")}


def test_old_report_coordinates_survive_the_upgrade(clean_db, monkeypatch):
    upgrade(clean_db, monkeypatch, "0001")
    with clean_db.begin() as connection:
        connection.execute(
            text("INSERT INTO services (name, category, source) VALUES ('s', 'water', 'crowd')")
        )
        connection.execute(
            text(
                "INSERT INTO reports (service_id, description, latitude, longitude, "
                "reporter_hash, created_at) VALUES (1, 'dry taps', -26.2, 28.04, 'h', now())"
            )
        )

    upgrade(clean_db, monkeypatch, "head")

    with clean_db.connect() as connection:
        row = connection.execute(
            text("SELECT ST_Y(location), ST_X(location) FROM reports")
        ).one()
    assert row == (-26.2, 28.04)


def test_downgrade_brings_back_plain_columns(clean_db, monkeypatch):
    upgrade(clean_db, monkeypatch, "head")
    command.downgrade(Config("alembic.ini"), "0001")

    columns = {c["name"] for c in inspect(clean_db).get_columns("reports")}
    assert {"latitude", "longitude"} <= columns
    assert "location" not in columns


def test_models_and_migrations_agree(clean_db, monkeypatch):
    """If this fails, a model changed without a new migration (or the other way round)."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.db import Base
    from app.migration_filter import include_object

    upgrade(clean_db, monkeypatch, "head")
    with clean_db.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={"include_object": include_object},
        )
        assert compare_metadata(context, Base.metadata) == []

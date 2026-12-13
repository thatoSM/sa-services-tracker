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
        row = connection.execute(text("SELECT ST_Y(location), ST_X(location) FROM reports")).one()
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


def test_old_incidents_and_reports_take_the_suburb_of_their_service(clean_db, monkeypatch):
    upgrade(clean_db, monkeypatch, "0005")
    with clean_db.begin() as connection:
        connection.execute(text("INSERT INTO areas (name) VALUES ('Old suburb')"))
        connection.execute(
            text(
                "INSERT INTO services (name, category, source, area_id) VALUES ('s', 'water', 'crowd', 1)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO incidents (service_id, title, stage, started_at) "
                "VALUES (1, 'old outage', 1, now())"
            )
        )
        connection.execute(
            text(
                "INSERT INTO reports (service_id, description, location, reporter_hash, created_at) "
                "VALUES (1, 'x', ST_SetSRID(ST_MakePoint(28, -26), 4326), 'h', now())"
            )
        )

    upgrade(clean_db, monkeypatch, "head")

    with clean_db.connect() as connection:
        assert connection.execute(text("SELECT area_id FROM incidents")).scalar() == 1
        assert connection.execute(text("SELECT area_id FROM reports")).scalar() == 1


def test_old_stage_numbers_are_renamed_and_can_be_undone(clean_db, monkeypatch):
    upgrade(clean_db, monkeypatch, "0006")
    with clean_db.begin() as connection:
        connection.execute(
            text("INSERT INTO services (name, category, source) VALUES ('s', 'water', 'crowd')")
        )
        connection.execute(
            text(
                "INSERT INTO users (id, email, role, created_at) VALUES ('u', 'u@x', 'resident', now())"
            )
        )
        # old stages: 1 reported, 2 confirmed, 3 fixing, 4 resolved
        for stage in (1, 2, 3, 4):
            connection.execute(
                text(
                    "INSERT INTO incidents (service_id, title, stage, started_at) "
                    f"VALUES (1, 'old {stage}', {stage}, now())"
                )
            )
        connection.execute(
            text(
                "INSERT INTO incident_updates (incident_id, user_id, from_stage, to_stage, created_at) "
                "VALUES (4, 'u', 3, 4, now())"
            )
        )

    upgrade(clean_db, monkeypatch, "head")
    with clean_db.connect() as connection:
        stages = connection.execute(text("SELECT stage FROM incidents ORDER BY id")).scalars().all()
        assert stages == [1, 2, 4, 5]  # reported, logged, technicians_fixing, restored
        update = connection.execute(
            text("SELECT from_stage, to_stage, source FROM incident_updates")
        ).one()
        assert update == (4, 5, "own_observation")

    command.downgrade(Config("alembic.ini"), "0006")
    with clean_db.connect() as connection:
        assert connection.execute(
            text("SELECT stage FROM incidents ORDER BY id")
        ).scalars().all() == [1, 2, 3, 4]

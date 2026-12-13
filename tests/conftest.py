import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

import app.config  # noqa: F401  (loads .env so TEST_DATABASE_URL can live there)
from app import models
from app.db import Base
from app.main import app
from app.models import User, utc_now
from app.web import get_db


@pytest.fixture(scope="session")
def engine():
    """Connect to the throwaway PostGIS test database."""
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.fail(
            "TEST_DATABASE_URL is not set. Start the database with 'docker compose up -d db' "
            "and copy .env.example to .env. The tests need PostGIS, so they do not fall back."
        )
    test_engine = create_engine(url)
    with test_engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def clean_db(engine):
    """Remove every tracker table before and after a test, so tests never affect each other."""

    def wipe():
        Base.metadata.drop_all(engine)
        with engine.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS alembic_version"))

    wipe()
    yield engine
    wipe()


@pytest.fixture
def session(clean_db):
    """A session on a fresh, empty set of tables."""
    Base.metadata.create_all(clean_db)
    with sessionmaker(bind=clean_db)() as db:
        yield db


@pytest.fixture
def incident(session):
    service = models.Service(name="Test Grid", category="electricity", source="crowd")
    session.add(service)
    session.flush()
    new_incident = models.Incident(service_id=service.id, title="Power out")
    session.add(new_incident)
    session.commit()
    return new_incident


@pytest.fixture
def client(session):
    """A test browser that uses the same fresh database as the session fixture."""
    factory = sessionmaker(bind=session.get_bind())

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def people(session):
    """Verified accounts alice, bob and carol, plus mallory who never verified her email."""
    now = utc_now()
    session.add_all(
        [
            User(id=name, email=f"{name}@example.com", verified_at=now)
            for name in ("alice", "bob", "carol")
        ]
    )
    session.add(User(id="mallory", email="mallory@example.com"))
    session.commit()


@pytest.fixture
def sign_in(client, session):
    """Call sign_in('alice') to make the test browser act as that account."""

    def do(user_id):
        from app.auth import make_session_cookie

        client.cookies.set("session", make_session_cookie(session.get(User, user_id)))

    return do

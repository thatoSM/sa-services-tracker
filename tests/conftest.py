import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.db import Base


@pytest.fixture
def session():
    """A fresh in-memory database for every test."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db:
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

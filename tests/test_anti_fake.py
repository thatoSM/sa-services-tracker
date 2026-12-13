"""Tests for the rules that make fake reports hard: one update per account, forward only."""

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.incidents import advance_stage, confidence, confidence_label
from app.models import Incident, IncidentUpdate, Service
from app.stages import Stage, StageError

pytestmark = pytest.mark.usefixtures("people")


@pytest.fixture
def two_incidents(session):
    service = Service(name="Grid", category="electricity", source="crowd")
    session.add(service)
    session.flush()
    first = Incident(service_id=service.id, title="First")
    second = Incident(service_id=service.id, title="Second")
    session.add_all([first, second])
    session.commit()
    return first, second


def test_database_itself_rejects_a_second_update_from_the_same_account(session, incident):
    """Even code that skips advance_stage() cannot get around the unique constraint."""
    for to_stage in (2, 3):
        session.add(
            IncidentUpdate(
                incident_id=incident.id, user_id="alice", from_stage=1, to_stage=to_stage
            )
        )
    with pytest.raises(IntegrityError):
        session.commit()


def test_same_account_can_update_different_incidents(session, two_incidents):
    first, second = two_incidents
    advance_stage(session, first.id, "alice", Stage.LOGGED)
    advance_stage(session, second.id, "alice", Stage.LOGGED)
    assert confidence(session, first.id) == 1
    assert confidence(session, second.id) == 1


def test_confidence_is_counted_per_incident(session, two_incidents):
    first, second = two_incidents
    advance_stage(session, first.id, "alice", Stage.LOGGED)
    advance_stage(session, first.id, "bob", Stage.TECHNICIANS_FIXING)
    assert confidence(session, first.id) == 2
    assert confidence(session, second.id) == 0


def test_a_rejected_update_leaves_no_trace(session, incident):
    advance_stage(session, incident.id, "alice", Stage.TECHNICIANS_FIXING)
    with pytest.raises(StageError):
        advance_stage(session, incident.id, "bob", Stage.LOGGED)  # backwards

    session.refresh(incident)
    updates = session.scalars(select(IncidentUpdate)).all()
    assert [u.user_id for u in updates] == ["alice"]
    assert confidence(session, incident.id) == 1


def test_a_number_that_is_not_a_stage_is_rejected(session, incident):
    with pytest.raises(ValueError):
        advance_stage(session, incident.id, "alice", 99)  # type: ignore[arg-type]
    assert session.scalars(select(IncidentUpdate)).all() == []


def test_a_resolved_incident_cannot_be_reopened(session, incident):
    advance_stage(session, incident.id, "alice", Stage.RESTORED)
    with pytest.raises(StageError):
        advance_stage(session, incident.id, "bob", Stage.TECHNICIANS_FIXING)


def test_stages_may_skip_ahead(session, incident):
    """Forward only does not mean one step at a time. A crew can fix something nobody confirmed."""
    advance_stage(session, incident.id, "alice", Stage.TECHNICIANS_FIXING)
    assert incident.stage == Stage.TECHNICIANS_FIXING


@pytest.mark.parametrize(
    "count, text", [(0, "confirmed by 0 people"), (1, "confirmed by 1 person")]
)
def test_label_wording(count, text):
    assert confidence_label(count) == text


def test_unverified_account_cannot_update(session, incident):
    with pytest.raises(StageError):
        advance_stage(session, incident.id, "mallory", Stage.LOGGED)
    assert confidence(session, incident.id) == 0


def test_unknown_account_cannot_update(session, incident):
    with pytest.raises(StageError):
        advance_stage(session, incident.id, "made-up-name", Stage.LOGGED)


def test_confidence_ignores_accounts_that_are_not_verified(session, incident):
    """Even if an update row exists, only verified accounts count towards confidence."""
    advance_stage(session, incident.id, "alice", Stage.LOGGED)
    session.add(
        IncidentUpdate(incident_id=incident.id, user_id="mallory", from_stage=2, to_stage=3)
    )
    session.commit()
    assert confidence(session, incident.id) == 1

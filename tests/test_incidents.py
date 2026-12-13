import pytest
from sqlalchemy import select

from app.incidents import advance_stage, confidence, confidence_label
from app.models import IncidentUpdate
from app.stages import Stage, StageError

pytestmark = pytest.mark.usefixtures("people")


def test_advance_updates_incident_and_appends_update(session, incident):
    advance_stage(session, incident.id, "alice", Stage.LOGGED, "seen on my street")

    assert incident.stage == Stage.LOGGED
    update = session.scalars(select(IncidentUpdate)).one()
    assert (update.user_id, update.from_stage, update.to_stage) == ("alice", 1, 2)


def test_stage_cannot_go_backwards(session, incident):
    advance_stage(session, incident.id, "alice", Stage.TECHNICIANS_FIXING)
    with pytest.raises(StageError):
        advance_stage(session, incident.id, "bob", Stage.LOGGED)
    assert incident.stage == Stage.TECHNICIANS_FIXING


def test_stage_cannot_stay_the_same(session, incident):
    with pytest.raises(StageError):
        advance_stage(session, incident.id, "alice", Stage.REPORTED)


def test_same_account_cannot_update_twice_and_nothing_is_saved(session, incident):
    advance_stage(session, incident.id, "alice", Stage.LOGGED)
    with pytest.raises(StageError):
        advance_stage(session, incident.id, "alice", Stage.TECHNICIANS_FIXING)

    session.refresh(incident)
    assert incident.stage == Stage.LOGGED
    assert len(session.scalars(select(IncidentUpdate)).all()) == 1


def test_unknown_incident_is_rejected(session):
    with pytest.raises(StageError):
        advance_stage(session, 999, "alice", Stage.LOGGED)


def test_resolving_sets_ended_at(session, incident):
    advance_stage(session, incident.id, "alice", Stage.RESTORED)
    assert incident.ended_at is not None


def test_confidence_counts_distinct_accounts(session, incident):
    assert confidence(session, incident.id) == 0
    advance_stage(session, incident.id, "alice", Stage.LOGGED)
    advance_stage(session, incident.id, "bob", Stage.TECHNICIANS_FIXING)
    assert confidence(session, incident.id) == 2


def test_label_never_says_official():
    assert confidence_label(1) == "confirmed by 1 person"
    assert confidence_label(3) == "confirmed by 3 people"
    assert "official" not in confidence_label(3).lower()

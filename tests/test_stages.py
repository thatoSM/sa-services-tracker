import pytest

from app.incidents import advance_stage
from app.stages import Stage, StageError, stage_label

pytestmark = pytest.mark.usefixtures("people")


def test_the_five_stages_in_order():
    assert [s.name for s in Stage] == [
        "REPORTED",
        "LOGGED",
        "FAULT_FINDING",
        "TECHNICIANS_FIXING",
        "RESTORED",
    ]
    assert [int(s) for s in Stage] == [1, 2, 3, 4, 5]


def test_labels_are_plain_words():
    assert stage_label(Stage.TECHNICIANS_FIXING) == "technicians fixing"
    assert stage_label(3) == "fault finding"


def test_every_forward_step_works_one_account_at_a_time(session, incident):
    for user, stage in [
        ("alice", Stage.LOGGED),
        ("bob", Stage.FAULT_FINDING),
        ("carol", Stage.TECHNICIANS_FIXING),
    ]:
        advance_stage(session, incident.id, user, stage)
        assert incident.stage == stage


def test_restored_sets_the_end_time_and_is_final(session, incident):
    advance_stage(session, incident.id, "alice", Stage.RESTORED)
    assert incident.ended_at is not None
    with pytest.raises(StageError):
        advance_stage(session, incident.id, "bob", Stage.TECHNICIANS_FIXING)


def test_update_records_where_the_stage_came_from_and_went_to(session, incident):
    from sqlalchemy import select

    from app.models import IncidentUpdate

    advance_stage(session, incident.id, "alice", Stage.FAULT_FINDING, source="utility_website")
    update = session.scalars(select(IncidentUpdate)).one()
    assert (update.from_stage, update.to_stage, update.source) == (1, 3, "utility_website")

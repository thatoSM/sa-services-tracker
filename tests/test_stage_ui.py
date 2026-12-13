import pytest
from sqlalchemy import select

from app.incidents import UPDATES_PER_ACCOUNT_PER_HOUR, advance_stage
from app.models import Incident, IncidentUpdate, Service, User, utc_now
from app.stages import Stage

pytestmark = pytest.mark.usefixtures("people")


def move(client, incident, stage, note=""):
    return client.post(f"/incidents/{incident.id}/stage", data={"stage": int(stage), "note": note})


def test_signed_out_visitor_sees_a_sign_in_prompt_not_buttons(client, incident):
    html = client.get(f"/incidents/{incident.id}").text
    assert "to update this incident" in html
    assert "Update this incident" not in html


def test_signed_in_visitor_sees_only_later_stages(client, session, incident, sign_in):
    advance_stage(session, incident.id, "bob", Stage.CONFIRMED)
    sign_in("alice")
    html = client.get(f"/incidents/{incident.id}").text
    assert '<option value="3">fixing</option>' in html
    assert '<option value="4">resolved</option>' in html
    assert '<option value="2">' not in html and '<option value="1">' not in html


def test_pressing_update_moves_the_stage_and_adds_history(client, session, incident, sign_in):
    sign_in("alice")
    response = move(client, incident, Stage.CONFIRMED, "I can see it")
    assert response.status_code == 200
    session.refresh(incident)
    assert incident.stage == Stage.CONFIRMED
    assert "I can see it" in response.text
    assert "confirmed by 1 person" in response.text


def test_form_is_gone_after_you_have_updated_once(client, session, incident, sign_in):
    sign_in("alice")
    move(client, incident, Stage.CONFIRMED)
    assert "Update this incident" not in client.get(f"/incidents/{incident.id}").text


def test_second_update_from_same_account_is_refused(client, session, incident, sign_in):
    sign_in("alice")
    move(client, incident, Stage.CONFIRMED)
    response = move(client, incident, Stage.FIXING)
    assert response.status_code == 400
    assert "already updated" in response.text
    session.refresh(incident)
    assert incident.stage == Stage.CONFIRMED


def test_going_backwards_is_refused(client, session, incident, sign_in):
    advance_stage(session, incident.id, "bob", Stage.FIXING)
    sign_in("alice")
    assert move(client, incident, Stage.CONFIRMED).status_code == 400


def test_not_a_stage_is_refused(client, session, incident, sign_in):
    sign_in("alice")
    assert move(client, incident, 99).status_code == 400


def test_signed_out_post_is_refused(client, session, incident):
    assert move(client, incident, Stage.CONFIRMED).status_code == 401
    session.refresh(incident)
    assert incident.stage == Stage.REPORTED


def test_unverified_account_cannot_post(client, session, incident, sign_in):
    sign_in("mallory")
    assert move(client, incident, Stage.CONFIRMED).status_code == 401


def test_unknown_incident_is_404(client, sign_in):
    sign_in("alice")
    assert client.post("/incidents/999/stage", data={"stage": 2}).status_code == 404


def test_long_note_is_refused(client, session, incident, sign_in):
    sign_in("alice")
    assert move(client, incident, Stage.CONFIRMED, "x" * 501).status_code == 400
    assert session.scalars(select(IncidentUpdate)).all() == []


def test_history_names_the_kind_of_account_but_never_the_email(client, session, incident):
    session.add(
        User(id="town", email="works@town.example", role="municipality", verified_at=utc_now())
    )
    session.commit()
    advance_stage(session, incident.id, "town", Stage.FIXING)
    html = client.get(f"/incidents/{incident.id}").text
    assert "by a municipality account" in html
    assert "works@town.example" not in html
    assert "official" not in html.lower().replace("not an official", "")


def test_hourly_update_cap(session):
    service = Service(name="S", category="water", source="crowd")
    session.add(service)
    session.flush()
    made = [
        Incident(service_id=service.id, title=f"I{n}")
        for n in range(UPDATES_PER_ACCOUNT_PER_HOUR + 1)
    ]
    session.add_all(made)
    session.commit()
    for incident in made[:UPDATES_PER_ACCOUNT_PER_HOUR]:
        advance_stage(session, incident.id, "alice", Stage.CONFIRMED)
    from app.stages import StageError

    with pytest.raises(StageError):
        advance_stage(session, made[-1].id, "alice", Stage.CONFIRMED)

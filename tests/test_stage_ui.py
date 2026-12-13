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
    advance_stage(session, incident.id, "bob", Stage.LOGGED)
    sign_in("alice")
    html = client.get(f"/incidents/{incident.id}").text
    assert '<option value="3">fault finding</option>' in html
    assert '<option value="4">technicians fixing</option>' in html
    assert '<option value="5">restored</option>' in html
    assert '<option value="2">' not in html and '<option value="1">' not in html


def test_pressing_update_moves_the_stage_and_adds_history(client, session, incident, sign_in):
    sign_in("alice")
    response = move(client, incident, Stage.LOGGED, "I can see it")
    assert response.status_code == 200
    session.refresh(incident)
    assert incident.stage == Stage.LOGGED
    assert "I can see it" in response.text
    assert "confirmed by 1 person" in response.text


def test_form_is_gone_after_you_have_updated_once(client, session, incident, sign_in):
    sign_in("alice")
    move(client, incident, Stage.LOGGED)
    assert "Update this incident" not in client.get(f"/incidents/{incident.id}").text


def test_second_update_from_same_account_is_refused(client, session, incident, sign_in):
    sign_in("alice")
    move(client, incident, Stage.LOGGED)
    response = move(client, incident, Stage.TECHNICIANS_FIXING)
    assert response.status_code == 400
    assert "already updated" in response.text
    session.refresh(incident)
    assert incident.stage == Stage.LOGGED


def test_going_backwards_is_refused(client, session, incident, sign_in):
    advance_stage(session, incident.id, "bob", Stage.TECHNICIANS_FIXING)
    sign_in("alice")
    assert move(client, incident, Stage.LOGGED).status_code == 400


def test_not_a_stage_is_refused(client, session, incident, sign_in):
    sign_in("alice")
    assert move(client, incident, 99).status_code == 400


def test_signed_out_post_is_refused(client, session, incident):
    assert move(client, incident, Stage.LOGGED).status_code == 401
    session.refresh(incident)
    assert incident.stage == Stage.REPORTED


def test_unverified_account_cannot_post(client, session, incident, sign_in):
    sign_in("mallory")
    assert move(client, incident, Stage.LOGGED).status_code == 401


def test_unknown_incident_is_404(client, sign_in):
    sign_in("alice")
    assert client.post("/incidents/999/stage", data={"stage": 2}).status_code == 404


def test_long_note_is_refused(client, session, incident, sign_in):
    sign_in("alice")
    assert move(client, incident, Stage.LOGGED, "x" * 501).status_code == 400
    assert session.scalars(select(IncidentUpdate)).all() == []


def test_history_names_the_kind_of_account_but_never_the_email(client, session, incident):
    session.add(
        User(id="town", email="works@town.example", role="municipality", verified_at=utc_now())
    )
    session.commit()
    advance_stage(session, incident.id, "town", Stage.TECHNICIANS_FIXING)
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
        advance_stage(session, incident.id, "alice", Stage.LOGGED)
    from app.stages import StageError

    with pytest.raises(StageError):
        advance_stage(session, made[-1].id, "alice", Stage.LOGGED)


def test_reference_number_and_source_are_saved_and_shown(client, session, incident, sign_in):
    sign_in("alice")
    response = client.post(
        f"/incidents/{incident.id}/stage",
        data={
            "stage": int(Stage.LOGGED),
            "utility_reference_number": "ESK-123/45",
            "source": "utility_message",
            "note": "they sent an SMS",
        },
    )
    assert response.status_code == 200
    update = session.scalars(select(IncidentUpdate)).one()
    assert (update.utility_reference_number, update.source) == ("ESK-123/45", "utility_message")
    assert "reference ESK-123/45" in response.text
    assert "Reference numbers people have entered: ESK-123/45" in response.text
    assert "A message from the utility or municipality" in response.text


def test_neighbours_see_the_reference_number_others_entered(client, session, incident, sign_in):
    advance_stage(session, incident.id, "bob", Stage.LOGGED, utility_reference_number="REF 9")
    sign_in("alice")
    assert "REF 9" in client.get(f"/incidents/{incident.id}").text
    assert client.get(f"/api/incidents/{incident.id}").json()["reference_numbers"] == ["REF 9"]


@pytest.mark.parametrize("bad", ["<script>", "a" * 65, "-leading dash", "semi;colon"])
def test_odd_reference_numbers_are_refused(client, session, incident, sign_in, bad):
    sign_in("alice")
    response = client.post(
        f"/incidents/{incident.id}/stage",
        data={"stage": int(Stage.LOGGED), "utility_reference_number": bad},
    )
    assert response.status_code == 400
    assert session.scalars(select(IncidentUpdate)).all() == []


def test_unknown_source_is_refused(client, session, incident, sign_in):
    sign_in("alice")
    response = client.post(
        f"/incidents/{incident.id}/stage", data={"stage": int(Stage.LOGGED), "source": "rumour"}
    )
    assert response.status_code == 400


def test_a_person_cannot_claim_to_be_the_status_page(client, session, incident, sign_in):
    sign_in("alice")
    response = client.post(
        f"/incidents/{incident.id}/stage", data={"stage": int(Stage.LOGGED), "source": "statuspage"}
    )
    assert response.status_code == 400


def test_no_reference_number_is_fine(client, session, incident, sign_in):
    sign_in("alice")
    assert move(client, incident, Stage.LOGGED).status_code == 200
    assert session.scalars(select(IncidentUpdate)).one().utility_reference_number is None

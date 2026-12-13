from datetime import datetime, timedelta

import pytest

from app.models import Area, Incident, IncidentUpdate, Service, User, utc_now
from app.scorecard import MIN_SAMPLES, municipality_scorecards

NOW = datetime(2026, 6, 30, 12, 0)


@pytest.fixture
def town(session):
    session.add(
        User(id="clerk", email="clerk@town.example", role="municipality", verified_at=utc_now())
    )
    session.add(User(id="resident", email="r@example.com", verified_at=utc_now()))
    area = Area(name="Suburb", municipality="Townsville")
    session.add(area)
    session.flush()
    session.add(Service(name="Suburb water", category="water", source="crowd", area_id=area.id))
    session.commit()
    return session.query(Service).one()


def incident(session, service, hours_ago, fixed_after_hours=None, stage=2):
    started = NOW - timedelta(hours=hours_ago)
    made = Incident(
        service_id=service.id,
        title="x",
        stage=stage,
        started_at=started,
        ended_at=started + timedelta(hours=fixed_after_hours) if fixed_after_hours else None,
    )
    session.add(made)
    session.commit()
    return made


def reply(session, made, user_id, hours_after_start):
    session.add(
        IncidentUpdate(
            incident_id=made.id,
            user_id=user_id,
            from_stage=1,
            to_stage=2,
            created_at=made.started_at + timedelta(hours=hours_after_start),
        )
    )
    session.commit()


def test_no_incidents_means_no_card(session, town):
    assert municipality_scorecards(session, NOW) == []


def test_response_rate_and_medians(session, town):
    for hours_to_reply, hours_to_fix in [(1, 5), (2, 6), (3, 7)]:
        made = incident(session, town, 48, hours_to_fix, stage=5)
        reply(session, made, "clerk", hours_to_reply)
    incident(session, town, 24)  # confirmed, no reply, still open

    [card] = municipality_scorecards(session, NOW)
    assert card["municipality"] == "Townsville"
    assert card["incidents"] == 4
    assert card["responded"] == 3
    assert card["response_percent"] == 75
    assert card["restored_percent"] == 75
    assert card["median_response"] == "2 hours"
    assert card["median_restoration"] == "6 hours"


def test_resident_replies_are_not_municipality_responses(session, town):
    made = incident(session, town, 10)
    reply(session, made, "resident", 1)
    assert municipality_scorecards(session, NOW)[0]["responded"] == 0


def test_only_the_first_municipality_reply_counts(session, town):
    session.add(
        User(id="clerk2", email="c2@town.example", role="municipality", verified_at=utc_now())
    )
    session.commit()
    made = incident(session, town, 10)
    reply(session, made, "clerk2", 5)
    reply(session, made, "clerk", 2)
    for _ in range(MIN_SAMPLES - 1):
        other = incident(session, town, 10)
        reply(session, other, "clerk", 2)
    assert municipality_scorecards(session, NOW)[0]["median_response"] == "2 hours"


def test_too_few_samples_says_so_instead_of_guessing(session, town):
    made = incident(session, town, 10)
    reply(session, made, "clerk", 1)
    assert municipality_scorecards(session, NOW)[0]["median_response"] == "not enough data"


def test_unconfirmed_and_old_incidents_are_left_out(session, town):
    incident(session, town, 10, stage=1)
    incident(session, town, 24 * 200)
    assert municipality_scorecards(session, NOW) == []


def test_areas_without_a_municipality_are_left_out(session):
    area = Area(name="Nowhere")
    session.add(area)
    session.flush()
    service = Service(name="s", category="water", source="crowd", area_id=area.id)
    session.add(service)
    session.commit()
    incident(session, service, 10)
    assert municipality_scorecards(session, NOW) == []


def test_page_and_api_carry_the_warning(client, session, town):
    real_now = utc_now().replace(tzinfo=None)
    made = Incident(
        service_id=town.id, title="x", stage=2, started_at=real_now - timedelta(hours=3)
    )
    session.add(made)
    session.commit()
    page = client.get("/municipalities").text
    assert "Townsville" in page
    assert "not on it, not that they are not working" in page
    assert client.get("/api/municipalities").json()[0]["incidents"] == 1

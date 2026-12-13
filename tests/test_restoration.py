from datetime import timedelta

import pytest

from app.models import Incident, Service, utc_now
from app.queries import MIN_SAMPLES, format_duration, get_incident, restoration_estimate

pytestmark = pytest.mark.usefixtures("people")

START = utc_now().replace(tzinfo=None) - timedelta(days=30)


def make_service(session, name="Grid", category="electricity"):
    service = Service(name=name, category=category, source="crowd")
    session.add(service)
    session.commit()
    return service


def resolved(session, service, hours):
    session.add(
        Incident(
            service_id=service.id,
            title="old",
            stage=4,
            started_at=START,
            ended_at=START + timedelta(hours=hours),
        )
    )
    session.commit()


@pytest.mark.parametrize(
    "seconds, text",
    [
        (20, "1 minute"),
        (60, "1 minute"),
        (40 * 60, "40 minutes"),
        (3 * 3600, "3 hours"),
        (3 * 86400, "3 days"),
    ],
)
def test_duration_wording(seconds, text):
    assert format_duration(seconds) == text


def test_median_not_average(session):
    service = make_service(session)
    for hours in (1, 2, 100):  # the average would be 34 hours, the median is 2
        resolved(session, service, hours)
    estimate = restoration_estimate(session, service)
    assert estimate["median_seconds"] == 2 * 3600
    assert estimate["sample_size"] == 3
    assert estimate["scope"] == "this service"


def test_even_number_of_incidents_takes_the_middle_pair(session):
    service = make_service(session)
    for hours in (1, 2, 3, 4):
        resolved(session, service, hours)
    assert restoration_estimate(session, service)["median_seconds"] == 2.5 * 3600


def test_too_few_incidents_gives_no_estimate(session):
    service = make_service(session)
    for hours in range(MIN_SAMPLES - 1):
        resolved(session, service, hours + 1)
    assert restoration_estimate(session, service) is None


def test_open_incidents_are_not_counted(session):
    service = make_service(session)
    for hours in (1, 2):
        resolved(session, service, hours)
    session.add(Incident(service_id=service.id, title="still open", started_at=START))
    session.commit()
    assert restoration_estimate(session, service) is None


def test_falls_back_to_the_same_category(session):
    quiet = make_service(session, "New suburb grid")
    busy = make_service(session, "Old suburb grid")
    for hours in (2, 4, 6):
        resolved(session, busy, hours)
    estimate = restoration_estimate(session, quiet)
    assert estimate["scope"] == "electricity services"
    assert estimate["median_seconds"] == 4 * 3600


def test_other_categories_are_not_mixed_in(session):
    water = make_service(session, "Water", "water")
    grid = make_service(session, "Grid", "electricity")
    for hours in (2, 4, 6):
        resolved(session, water, hours)
    assert restoration_estimate(session, grid) is None


def test_incident_page_and_api_show_the_estimate(client, session):
    service = make_service(session)
    for hours in (2, 4, 6):
        resolved(session, service, hours)
    current = Incident(service_id=service.id, title="Power out")
    session.add(current)
    session.commit()

    assert get_incident(session, current.id)["restoration_estimate"]["text"] == "4 hours"
    html = client.get(f"/incidents/{current.id}").text
    assert "about 4 hours" in html and "not a promise" in html
    assert (
        client.get(f"/api/incidents/{current.id}").json()["restoration_estimate"]["sample_size"]
        == 3
    )


def test_resolved_incident_shows_no_estimate(session):
    service = make_service(session)
    for hours in (2, 4, 6):
        resolved(session, service, hours)
    done = session.query(Incident).first()
    assert get_incident(session, done.id)["restoration_estimate"] is None

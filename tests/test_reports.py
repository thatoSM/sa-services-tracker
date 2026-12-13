from datetime import timedelta

import pytest
from sqlalchemy import select

from app import auth
from app.models import Incident, Report, Service, User
from app.reports import (
    REPORTS_PER_ACCOUNT_PER_HOUR,
    REPORTS_PER_IP_PER_HOUR,
    ReportError,
    create_report,
)
from app.stages import Stage

pytestmark = pytest.mark.usefixtures("people")

SANDTON = (-26.1076, 28.0567)


@pytest.fixture
def services(session):
    made = [Service(name=f"Service {n}", category="electricity", source="crowd") for n in range(12)]
    session.add_all(made)
    session.commit()
    return made


def report(session, user_id, service, ip="ip1", text="no power", place=SANDTON, now=None):
    return create_report(session, session.get(User, user_id), service.id, text, *place, ip, now=now)


def test_first_report_starts_an_incident(session, services):
    saved = report(session, "alice", services[0])
    incident = session.get(Incident, saved.incident_id)
    assert incident.stage == Stage.REPORTED
    assert incident.service_id == services[0].id


def test_later_report_joins_the_open_incident(session, services):
    first = report(session, "alice", services[0])
    second = report(session, "bob", services[0])
    assert first.incident_id == second.incident_id
    assert len(session.scalars(select(Incident)).all()) == 1


def test_report_after_resolution_starts_a_new_incident(session, services):
    first = report(session, "alice", services[0])
    session.get(Incident, first.incident_id).stage = int(Stage.RESTORED)
    session.commit()
    second = report(session, "bob", services[0])
    assert second.incident_id != first.incident_id


@pytest.mark.parametrize("place", [(0, 0), (51.5, -0.12), (-26.1, 40.0), (-45.0, 28.0)])
def test_location_outside_south_africa_is_refused(session, services, place):
    with pytest.raises(ReportError):
        report(session, "alice", services[0], place=place)


@pytest.mark.parametrize("text", ["", "   ", "x" * 501])
def test_bad_description_is_refused(session, services, text):
    with pytest.raises(ReportError):
        report(session, "alice", services[0], text=text)


def test_unknown_service_is_refused(session):
    with pytest.raises(ReportError):
        create_report(session, session.get(User, "alice"), 999, "x", *SANDTON, "ip1")


def test_account_limit_per_hour(session, services):
    for n in range(REPORTS_PER_ACCOUNT_PER_HOUR):
        report(session, "alice", services[n], ip=f"ip{n}")
    with pytest.raises(auth.RateLimited):
        report(session, "alice", services[REPORTS_PER_ACCOUNT_PER_HOUR], ip="other")


def test_ip_limit_per_hour_even_across_accounts(session, services):
    names = ["alice", "bob", "carol"]
    for n in range(REPORTS_PER_IP_PER_HOUR):
        report(session, names[n % 3], services[n], ip="shared")
    with pytest.raises(auth.RateLimited):
        report(session, "alice", services[11], ip="shared")


def test_same_account_cannot_repeat_the_same_service_within_half_an_hour(session, services):
    start = auth._naive_now() - timedelta(hours=3)
    report(session, "alice", services[0], now=start)
    with pytest.raises(auth.RateLimited):
        report(session, "alice", services[0], now=start + timedelta(minutes=10))
    assert report(session, "alice", services[0], now=start + timedelta(minutes=31))


def test_limits_reset_after_an_hour(session, services):
    start = auth._naive_now() - timedelta(hours=2)
    for n in range(REPORTS_PER_ACCOUNT_PER_HOUR):
        report(session, "alice", services[n], now=start, ip=f"ip{n}")
    assert report(session, "alice", services[6], ip="fresh")


def test_ip_is_stored_hashed(session, services):
    saved = report(session, "alice", services[0], ip=auth.hash_ip("203.0.113.9"))
    assert "203.0.113.9" not in saved.reporter_hash


# ---------- through the website ----------


def payload(service, **changes):
    body = {
        "service_id": service.id,
        "description": "no power",
        "latitude": -26.1,
        "longitude": 28.0,
    }
    return body | changes


def test_api_needs_sign_in(client, session, services):
    assert client.post("/api/reports", json=payload(services[0])).status_code == 401
    assert session.scalars(select(Report)).all() == []


def test_unverified_account_cannot_report(client, session, services, sign_in):
    sign_in("mallory")
    assert client.post("/api/reports", json=payload(services[0])).status_code == 401


def test_api_saves_a_report(client, session, services, sign_in):
    sign_in("alice")
    response = client.post("/api/reports", json=payload(services[0]))
    assert response.status_code == 201
    saved = session.get(Report, response.json()["report_id"])
    assert saved.user_id == "alice"
    assert saved.incident_id == response.json()["incident_id"]


def test_api_rate_limit_gives_429_with_retry_after(client, session, services, sign_in):
    sign_in("alice")
    assert client.post("/api/reports", json=payload(services[0])).status_code == 201
    again = client.post("/api/reports", json=payload(services[0]))
    assert again.status_code == 429
    assert int(again.headers["Retry-After"]) > 0


def test_api_rejects_bad_input_with_400_or_422(client, session, services, sign_in):
    sign_in("alice")
    assert client.post("/api/reports", json=payload(services[0], latitude=0)).status_code == 400
    assert (
        client.post("/api/reports", json=payload(services[0], description="x" * 501)).status_code
        == 422
    )


def test_report_page_and_form(client, session, services, sign_in):
    assert "sign in" in client.get("/report").text.lower()
    sign_in("alice")
    assert "Service 0" in client.get("/report").text
    done = client.post(
        "/report",
        data={
            "service_id": services[0].id,
            "description": "dark",
            "latitude": -26.1,
            "longitude": 28.0,
        },
    )
    assert "Your report is saved" in done.text


def test_incident_page_counts_reports(client, session, services, sign_in):
    sign_in("alice")
    made = client.post("/api/reports", json=payload(services[0])).json()
    page = client.get(f"/incidents/{made['incident_id']}").text
    assert "1 report from the public" in page

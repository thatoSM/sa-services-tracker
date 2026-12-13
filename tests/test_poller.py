import httpx
import pytest
from sqlalchemy import select

from app import poller
from app.incidents import confidence
from app.models import Incident, IncidentUpdate, Service
from app.queries import get_incident
from app.stages import Stage


def client_returning(indicator="none", description="All Systems Operational", status=200):
    def handler(request):
        assert request.url.path == "/api/v2/status.json"
        if status != 200:
            return httpx.Response(status)
        return httpx.Response(
            200, json={"status": {"indicator": indicator, "description": description}}
        )

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture
def service(session):
    made = Service(
        name="Example Cloud",
        category="online",
        source="statuspage",
        source_ref="https://status.example.com",
    )
    session.add(made)
    session.commit()
    return made


def test_outage_on_the_page_opens_a_confirmed_incident(session, service):
    outcome = poller.poll_service(session, client_returning("major", "Major Outage"), service)
    assert outcome == "opened"
    incident = session.scalars(select(Incident)).one()
    assert incident.stage == Stage.CONFIRMED
    assert "Major Outage" in incident.title


def test_automatic_checks_do_not_count_as_people(session, service):
    poller.poll_service(session, client_returning("minor", "Degraded"), service)
    incident = session.scalars(select(Incident)).one()
    assert confidence(session, incident.id) == 0
    detail = get_incident(session, incident.id)
    assert detail["confirmed_label"] == "confirmed by 0 people"
    assert detail["history"][0]["by"] == "an automatic status check"


def test_same_outage_does_not_open_a_second_incident(session, service):
    poller.poll_service(session, client_returning("major"), service)
    assert poller.poll_service(session, client_returning("major"), service) == "unchanged"
    assert len(session.scalars(select(Incident)).all()) == 1


def test_recovery_resolves_the_incident_it_opened(session, service):
    poller.poll_service(session, client_returning("major"), service)
    assert poller.poll_service(session, client_returning("none"), service) == "resolved"
    incident = session.scalars(select(Incident)).one()
    assert incident.stage == Stage.RESOLVED
    assert incident.ended_at is not None
    assert len(session.scalars(select(IncidentUpdate)).all()) == 2


def test_recovery_leaves_a_crowd_incident_alone(session, service):
    crowd = Incident(service_id=service.id, title="People say it is down")
    session.add(crowd)
    session.commit()
    assert poller.poll_service(session, client_returning("none"), service) == "unchanged"
    session.refresh(crowd)
    assert crowd.stage == Stage.REPORTED


def test_all_good_and_nothing_open_changes_nothing(session, service):
    assert poller.poll_service(session, client_returning("none"), service) == "unchanged"
    assert session.scalars(select(Incident)).all() == []


def test_a_broken_page_changes_nothing(session, service):
    poller.poll_service(session, client_returning("major"), service)
    assert poller.poll_service(session, client_returning(status=500), service) == "unreadable"
    assert session.scalars(select(Incident)).one().stage == Stage.CONFIRMED


def test_garbled_reply_is_unreadable(session, service):
    garbled = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"oops": 1}))
    )
    assert poller.poll_service(session, garbled, service) == "unreadable"


def test_plain_http_addresses_are_refused(session):
    never_called = httpx.Client(
        transport=httpx.MockTransport(lambda r: pytest.fail("should not call"))
    )
    insecure = Service(
        name="Bad", category="online", source="statuspage", source_ref="http://status.example.com"
    )
    session.add(insecure)
    session.commit()
    assert poller.poll_service(session, never_called, insecure) == "unreadable"


def test_poll_all_only_looks_at_status_page_services(session, service):
    session.add(Service(name="Crowd thing", category="water", source="crowd"))
    session.commit()
    assert poller.poll_all(session, client_returning("major")) == {"opened": 1}


def test_poller_stays_off_by_default():
    from app import config

    assert config.POLLER_ENABLED is False

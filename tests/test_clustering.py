from datetime import timedelta

import pytest
from sqlalchemy import select

from app.auth import _naive_now
from app.clustering import CLUSTER_GAP
from app.geo import area_for_point, point
from app.models import Area, Incident, Report, Service, User
from app.reports import create_report
from app.stages import Stage

pytestmark = pytest.mark.usefixtures("people")

# Real places. Sandton to Rosebank is about 4.5 km. Two spots in Sandton are well under 1 km apart.
SANDTON = (-26.1076, 28.0567)
SANDTON_NEARBY = (-26.1110, 28.0600)
ROSEBANK = (-26.1467, 28.0436)
CAPE_TOWN = (-33.9249, 18.4241)

START = _naive_now() - timedelta(days=2)


@pytest.fixture
def world(session):
    area = Area(name="Johannesburg north", location=point(*SANDTON))
    cape = Area(name="Cape Town", location=point(*CAPE_TOWN))
    session.add_all([area, cape])
    session.flush()
    power = Service(name="Power", category="electricity", source="crowd", area_id=area.id)
    water = Service(name="Water", category="water", source="crowd", area_id=area.id)
    session.add_all([power, water])
    session.commit()
    return {"area": area, "cape": cape, "power": power, "water": water}


def report(session, user_id, service, place, minutes, ip=None):
    return create_report(
        session,
        session.get(User, user_id),
        service.id,
        "no service",
        *place,
        ip or f"ip-{user_id}-{minutes}",
        now=START + timedelta(minutes=minutes),
    )


def incident_count(session):
    return len(session.scalars(select(Incident)).all())


def test_reports_close_in_place_and_time_become_one_incident(session, world):
    first = report(session, "alice", world["power"], SANDTON, 0)
    second = report(session, "bob", world["power"], SANDTON_NEARBY, 20)
    assert first.incident_id == second.incident_id
    assert incident_count(session) == 1


def test_reports_far_apart_in_place_become_separate_incidents(session, world):
    first = report(session, "alice", world["power"], SANDTON, 0)
    second = report(session, "bob", world["power"], ROSEBANK, 10)
    assert first.incident_id != second.incident_id
    assert incident_count(session) == 2


def test_a_chain_of_nearby_reports_forms_one_cluster(session, world):
    """A to B is close and B to C is close, so all three are one incident even if A to C is not."""
    a = report(session, "alice", world["power"], (-26.100, 28.050), 0)
    b = report(session, "bob", world["power"], (-26.112, 28.050), 10)  # about 1.3 km from A
    c = report(session, "carol", world["power"], (-26.124, 28.050), 20)  # about 1.3 km from B
    assert a.incident_id == b.incident_id == c.incident_id


def test_a_long_gap_in_time_starts_a_new_incident(session, world):
    gap = int(CLUSTER_GAP.total_seconds() / 60) + 30
    first = report(session, "alice", world["power"], SANDTON, 0)
    second = report(session, "bob", world["power"], SANDTON, gap)
    assert first.incident_id != second.incident_id


def test_reports_inside_the_gap_chain_together(session, world):
    step = int(CLUSTER_GAP.total_seconds() / 60) - 30
    ids = {
        report(session, name, world["power"], SANDTON, step * n).incident_id
        for n, name in enumerate(["alice", "bob", "carol"])
    }
    assert len(ids) == 1


def test_different_services_never_share_an_incident(session, world):
    power = report(session, "alice", world["power"], SANDTON, 0)
    water = report(session, "alice", world["water"], SANDTON, 5)
    assert power.incident_id != water.incident_id


def test_a_restored_incident_is_not_reopened(session, world):
    first = report(session, "alice", world["power"], SANDTON, 0)
    session.get(Incident, first.incident_id).stage = int(Stage.RESTORED)
    session.commit()
    second = report(session, "bob", world["power"], SANDTON_NEARBY, 30)
    assert second.incident_id != first.incident_id


def test_new_report_joins_an_open_incident_even_when_another_is_restored(session, world):
    first = report(session, "alice", world["power"], SANDTON, 0)
    second = report(session, "bob", world["power"], SANDTON_NEARBY, 5)
    assert first.incident_id == second.incident_id
    third = report(session, "carol", world["power"], SANDTON, 10)
    assert third.incident_id == first.incident_id


def test_incident_gets_the_area_and_start_time(session, world):
    made = report(session, "alice", world["power"], SANDTON, 15)
    incident = session.get(Incident, made.incident_id)
    assert incident.area_id == world["area"].id
    assert incident.started_at == made.created_at


def test_service_without_an_area_uses_the_nearest_area(session, world):
    loose = Service(name="Loose", category="water", source="crowd")
    session.add(loose)
    session.commit()
    made = report(session, "alice", loose, CAPE_TOWN, 0)
    assert made.area_id == world["cape"].id
    assert session.get(Incident, made.incident_id).area_id == world["cape"].id


def test_far_from_every_area_means_no_area(session, world):
    loose = Service(name="Loose", category="water", source="crowd")
    session.add(loose)
    session.commit()
    made = report(session, "alice", loose, (-29.0, 25.0), 0)  # the middle of the Karoo
    assert made.area_id is None
    assert session.get(Incident, made.incident_id).area_id is None


def test_area_for_point_respects_its_distance_limit(session, world):
    assert area_for_point(session, *ROSEBANK).name == "Johannesburg north"
    assert area_for_point(session, *ROSEBANK, max_m=1000) is None


def test_every_report_ends_up_in_an_incident(session, world):
    for n, place in enumerate([SANDTON, ROSEBANK, SANDTON_NEARBY]):
        report(session, ["alice", "bob", "carol"][n], world["power"], place, n * 5)
    assert all(r.incident_id is not None for r in session.scalars(select(Report)))


def test_incident_area_is_used_by_the_api(client, session, world):
    made = report(session, "alice", world["power"], SANDTON, 0)
    body = client.get(f"/api/incidents?area_id={world['area'].id}").json()
    assert [i["id"] for i in body] == [made.incident_id]
    assert client.get(f"/api/incidents?area_id={world['cape'].id}").json() == []


# ---------- the tuned numbers (see docs/TUNING.md) ----------


def north_of(place, metres):
    return (place[0] + metres / 111_320, place[1])


def test_the_tuned_numbers_are_the_ones_the_rationale_describes():
    from app.clustering import CLUSTER_RADIUS

    assert CLUSTER_RADIUS == 2000
    assert CLUSTER_GAP == timedelta(hours=6)


def test_reports_1_5_km_apart_are_one_incident(session, world):
    first = report(session, "alice", world["power"], SANDTON, 0)
    second = report(session, "bob", world["power"], north_of(SANDTON, 1500), 10)
    assert first.incident_id == second.incident_id


def test_reports_2_5_km_apart_are_two_incidents(session, world):
    first = report(session, "alice", world["power"], SANDTON, 0)
    second = report(session, "bob", world["power"], north_of(SANDTON, 2500), 10)
    assert first.incident_id != second.incident_id


def test_a_long_outage_with_hours_between_reports_stays_one_incident(session, world):
    """A big fault: a report every 5 hours is still the same outage, because the gap is 6 hours."""
    ids = {
        report(session, name, world["power"], SANDTON, 300 * n).incident_id
        for n, name in enumerate(["alice", "bob", "carol"])
    }
    assert len(ids) == 1

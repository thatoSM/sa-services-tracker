from datetime import datetime, timedelta

import pytest

from app.auth import _naive_now
from app.geo import point
from app.models import Area, Incident, Service
from app.reliability import area_record, merge_intervals

NOW = datetime(2026, 6, 30, 12, 0)


def hours_ago(n):
    return NOW - timedelta(hours=n)


@pytest.fixture
def area(session):
    made = Area(name="Sandton", location=point(-26.1, 28.05))
    session.add(made)
    session.flush()
    session.add(
        Service(name="Sandton power", category="electricity", source="crowd", area_id=made.id)
    )
    session.commit()
    return made


def add_incident(session, area, started, ended=None, stage=4):
    service = session.query(Service).filter_by(area_id=area.id).one()
    session.add(
        Incident(service_id=service.id, title="x", stage=stage, started_at=started, ended_at=ended)
    )
    session.commit()


def test_merge_intervals_joins_overlaps():
    a, b, c, d = (NOW + timedelta(hours=n) for n in (0, 3, 2, 5))
    assert merge_intervals([(a, b), (c, d)]) == [(a, d)]
    assert merge_intervals([(a, c), (b, d)]) == [(a, c), (b, d)]
    assert merge_intervals([]) == []


def test_empty_area_is_perfect(session, area):
    record = area_record(session, area, NOW)
    assert record["uptime_percent"] == 100
    assert record["incident_count"] == 0
    assert record["downtime_text"] == "none"


def test_downtime_and_uptime(session, area):
    add_incident(session, area, hours_ago(30), hours_ago(20))  # 10 hours
    record = area_record(session, area, NOW, window_days=1)
    assert record["incident_count"] == 1
    assert record["downtime_seconds"] == 4 * 3600  # only the part inside the 24 hour window
    assert record["uptime_percent"] == round(100 * (1 - 4 / 24), 2)


def test_overlapping_outages_are_not_counted_twice(session, area):
    add_incident(session, area, hours_ago(10), hours_ago(4))
    add_incident(session, area, hours_ago(8), hours_ago(2))
    record = area_record(session, area, NOW, window_days=1)
    assert record["incident_count"] == 2
    assert record["downtime_seconds"] == 8 * 3600  # 10 hours ago to 2 hours ago


def test_open_incident_counts_up_to_now(session, area):
    add_incident(session, area, hours_ago(5), None, stage=2)
    record = area_record(session, area, NOW, window_days=1)
    assert record["open_now"] == 1
    assert record["downtime_seconds"] == 5 * 3600


def test_old_incidents_fall_out_of_the_window(session, area):
    add_incident(session, area, NOW - timedelta(days=200), NOW - timedelta(days=199))
    assert area_record(session, area, NOW)["incident_count"] == 0


def test_unconfirmed_reports_cannot_hurt_a_suburb(session, area):
    add_incident(session, area, hours_ago(10), None, stage=1)
    record = area_record(session, area, NOW)
    assert record["incident_count"] == 0
    assert record["uptime_percent"] == 100


def test_other_areas_are_not_mixed_in(session, area):
    other = Area(name="Elsewhere")
    session.add(other)
    session.flush()
    session.add(
        Service(name="Other power", category="electricity", source="crowd", area_id=other.id)
    )
    session.commit()
    add_incident(session, other, hours_ago(10), hours_ago(2))
    assert area_record(session, area, NOW)["incident_count"] == 0


def test_pages_and_api(client, session, area):
    real_now = _naive_now()
    add_incident(session, area, real_now - timedelta(hours=3), real_now - timedelta(hours=1))
    assert "Sandton" in client.get("/areas").text
    page = client.get(f"/areas/{area.id}").text
    assert "Uptime" in page and "not a measurement" in page
    assert client.get("/api/areas").json()[0]["area"] == "Sandton"
    assert client.get(f"/api/areas/{area.id}").json()["incident_count"] == 1
    assert client.get("/areas/999").status_code == 404
    assert client.get("/api/areas/999").status_code == 404

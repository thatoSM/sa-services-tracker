import pytest

from app.geo import nearest_area, point, reports_near
from app.models import Area, Report, Service

# Real places, so the distances in these tests are easy to sanity check.
SANDTON = (-26.1076, 28.0567)
ROSEBANK = (-26.1467, 28.0436)  # about 4.5 km from Sandton
CAPE_TOWN = (-33.9249, 18.4241)


def make_report(session, service, place, description="no power"):
    report = Report(
        service_id=service.id,
        description=description,
        location=point(*place),
        reporter_hash="h",
    )
    session.add(report)
    return report


@pytest.fixture
def service(session):
    new_service = Service(name="Grid", category="electricity", source="crowd")
    session.add(new_service)
    session.commit()
    return new_service


def test_point_takes_latitude_first(session):
    area = Area(name="Sandton", location=point(*SANDTON))
    session.add(area)
    session.commit()
    session.refresh(area)

    assert session.scalar(area.location.ST_Y()) == SANDTON[0]  # latitude
    assert session.scalar(area.location.ST_X()) == SANDTON[1]  # longitude


@pytest.mark.parametrize("latitude, longitude", [(91, 0), (-91, 0), (0, 181), (0, -181)])
def test_point_rejects_impossible_coordinates(latitude, longitude):
    with pytest.raises(ValueError):
        point(latitude, longitude)


def test_reports_near_uses_metres_and_sorts_nearest_first(session, service):
    far = make_report(session, service, CAPE_TOWN, "far")
    mid = make_report(session, service, ROSEBANK, "mid")
    close = make_report(session, service, SANDTON, "close")
    session.commit()

    assert reports_near(session, *SANDTON, radius_m=1_000) == [close]
    assert reports_near(session, *SANDTON, radius_m=10_000) == [close, mid]
    assert far not in reports_near(session, *SANDTON, radius_m=100_000)


def test_nearest_area_picks_the_closest_centre(session):
    session.add_all(
        [
            Area(name="Sandton", location=point(*SANDTON)),
            Area(name="Cape Town", location=point(*CAPE_TOWN)),
            Area(name="No centre yet"),
        ]
    )
    session.commit()

    assert nearest_area(session, *ROSEBANK).name == "Sandton"


def test_nearest_area_is_none_when_there_are_no_areas(session):
    assert nearest_area(session, *SANDTON) is None

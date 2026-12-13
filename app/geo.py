"""Helpers for places on the map.

PostGIS wants longitude first, then latitude. People say it the other way round
("lat, lon"), so every helper here takes latitude first and flips it for us.
"""

from geoalchemy2 import Geography, WKTElement
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session

from app.models import Area, Report


def point(latitude: float, longitude: float) -> WKTElement:
    """Build a PostGIS point from a latitude and a longitude."""
    if not -90 <= latitude <= 90:
        raise ValueError(f"Latitude {latitude} is outside -90 to 90.")
    if not -180 <= longitude <= 180:
        raise ValueError(f"Longitude {longitude} is outside -180 to 180.")
    return WKTElement(f"POINT({longitude} {latitude})", srid=4326)


def reports_near(
    session: Session, latitude: float, longitude: float, radius_m: float
) -> list[Report]:
    """Return reports within radius_m metres of a spot, nearest first."""
    spot = cast(point(latitude, longitude), Geography)
    here = cast(Report.location, Geography)
    query = (
        select(Report)
        .where(func.ST_DWithin(here, spot, radius_m))
        .order_by(func.ST_Distance(here, spot))
    )
    return list(session.scalars(query))


def nearest_area(session: Session, latitude: float, longitude: float) -> Area | None:
    """Return the area whose centre is closest to a spot, or None if no area has a centre."""
    spot = point(latitude, longitude)
    query = (
        select(Area)
        .where(Area.location.is_not(None))
        .order_by(Area.location.ST_Distance(spot))
        .limit(1)
    )
    return session.scalars(query).first()


MAX_AREA_DISTANCE_M = 50_000


def area_for_point(
    session: Session, latitude: float, longitude: float, max_m: float = MAX_AREA_DISTANCE_M
) -> Area | None:
    """The area whose centre is nearest a spot, if one is within max_m metres. Otherwise None."""
    spot = cast(point(latitude, longitude), Geography)
    here = cast(Area.location, Geography)
    query = (
        select(Area)
        .where(Area.location.is_not(None), func.ST_DWithin(here, spot, max_m))
        .order_by(func.ST_Distance(here, spot))
        .limit(1)
    )
    return session.scalars(query).first()

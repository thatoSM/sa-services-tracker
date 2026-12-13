"""How reliable each suburb's services have been, from the incidents on record.

Only incidents that someone has logged (moved past "reported") count. An incident that is only "reported"
could be a single fake report, and it must not be able to hurt a suburb's record.
"""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import _naive_now
from app.models import Area, Incident, Service
from app.queries import INCIDENT_AREA, format_duration
from app.stages import Stage

WINDOW_DAYS = 90


def merge_intervals(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    """Join overlapping time ranges, so two outages at once are not counted twice."""
    merged: list[tuple[datetime, datetime]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def area_record(
    session: Session, area: Area, now: datetime | None = None, window_days: int = WINDOW_DAYS
) -> dict:
    """The record for one area over the last window_days days."""
    now = now or _naive_now()
    window_start = now - timedelta(days=window_days)

    incidents = session.scalars(
        select(Incident)
        .join(Service, Service.id == Incident.service_id)
        .where(
            INCIDENT_AREA == area.id,
            Incident.stage >= int(Stage.LOGGED),
            Incident.started_at < now,
            (Incident.ended_at.is_(None)) | (Incident.ended_at > window_start),
        )
    ).all()

    clipped = [(max(i.started_at, window_start), min(i.ended_at or now, now)) for i in incidents]
    down = merge_intervals([(a, b) for a, b in clipped if b > a])
    downtime = sum((b - a).total_seconds() for a, b in down)
    window_seconds = window_days * 86400
    longest = max((b - a).total_seconds() for a, b in clipped) if clipped else 0

    return {
        "area_id": area.id,
        "area": area.name,
        "municipality": getattr(area, "municipality", None),
        "window_days": window_days,
        "incident_count": len(incidents),
        "open_now": sum(1 for i in incidents if i.ended_at is None),
        "downtime_seconds": downtime,
        "downtime_text": format_duration(downtime) if downtime else "none",
        "longest_outage_text": format_duration(longest) if longest else "none",
        "uptime_percent": round(100 * (1 - downtime / window_seconds), 2),
    }


def all_area_records(session: Session, now: datetime | None = None) -> list[dict]:
    areas = session.scalars(select(Area).order_by(Area.name)).all()
    return [area_record(session, area, now) for area in areas]

"""Read-only questions the website asks the database."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.incidents import confidence_label
from app.models import Area, Incident, IncidentUpdate, Report, Service, User
from app.stages import Stage

# Who made an update, in words. We never show email addresses or account ids.
ROLE_LABELS = {
    "resident": "a resident account",
    "municipality": "a municipality account",
    "system": "an automatic status check",
}


def _people_count():
    """A subquery: for each incident, how many distinct verified accounts updated it."""
    return (
        select(
            IncidentUpdate.incident_id.label("incident_id"),
            func.count(func.distinct(IncidentUpdate.user_id)).label("people"),
        )
        .join(User, User.id == IncidentUpdate.user_id)
        .where(User.verified_at.is_not(None), User.role != "system")
        .group_by(IncidentUpdate.incident_id)
        .subquery()
    )


def _row_to_dict(row) -> dict:
    incident, service, latitude, longitude, people = row
    people = people or 0
    return {
        "id": incident.id,
        "title": incident.title,
        "service": service.name,
        "category": service.category,
        "stage": Stage(incident.stage).name.lower(),
        "stage_number": incident.stage,
        "confirmed_by": people,
        "confirmed_label": confidence_label(people),
        "started_at": incident.started_at.isoformat(),
        "ended_at": incident.ended_at.isoformat() if incident.ended_at else None,
        "latitude": latitude,
        "longitude": longitude,
    }


def list_incidents(session: Session, include_resolved: bool = False) -> list[dict]:
    """Return incidents, newest first. Latitude and longitude are None without an area."""
    people = _people_count()
    query = (
        select(
            Incident,
            Service,
            func.ST_Y(Area.location),
            func.ST_X(Area.location),
            people.c.people,
        )
        .join(Service, Incident.service_id == Service.id)
        .outerjoin(Area, Service.area_id == Area.id)
        .outerjoin(people, people.c.incident_id == Incident.id)
        .order_by(Incident.started_at.desc(), Incident.id.desc())
    )
    if not include_resolved:
        query = query.where(Incident.stage != int(Stage.RESOLVED))
    return [_row_to_dict(row) for row in session.execute(query)]


def get_incident(session: Session, incident_id: int) -> dict | None:
    """Return one incident with its history, or None. Account ids are never included."""
    people = _people_count()
    row = session.execute(
        select(
            Incident,
            Service,
            func.ST_Y(Area.location),
            func.ST_X(Area.location),
            people.c.people,
        )
        .join(Service, Incident.service_id == Service.id)
        .outerjoin(Area, Service.area_id == Area.id)
        .outerjoin(people, people.c.incident_id == Incident.id)
        .where(Incident.id == incident_id)
    ).first()
    if row is None:
        return None

    detail = _row_to_dict(row)
    detail["report_count"] = (
        session.scalar(select(func.count()).select_from(Report).where(Report.incident_id == incident_id))
        or 0
    )
    updates = session.execute(
        select(IncidentUpdate, User.role)
        .outerjoin(User, User.id == IncidentUpdate.user_id)
        .where(IncidentUpdate.incident_id == incident_id)
        .order_by(IncidentUpdate.created_at, IncidentUpdate.id)
    )
    detail["history"] = [
        {
            "from_stage": Stage(u.from_stage).name.lower(),
            "to_stage": Stage(u.to_stage).name.lower(),
            "note": u.note,
            "at": u.created_at.isoformat(),
            "by": ROLE_LABELS.get(role, "an account"),
        }
        for u, role in updates
    ]
    return detail

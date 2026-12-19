"""Read-only questions the website asks the database."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.incidents import SOURCES, confidence_label
from app.models import Area, Incident, IncidentUpdate, Report, Service, User
from app.stages import Stage
from app.trust import confidence_scores, level_for

# Who made an update, in words. We never show email addresses or account ids.
ROLE_LABELS = {
    "resident": "a resident account",
    "municipality": "a municipality account",
    "system": "an automatic status check",
}


# An incident's suburb is the one stored on the incident. Older rows without one fall back to
# the suburb of the service.
INCIDENT_AREA = func.coalesce(Incident.area_id, Service.area_id)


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


MIN_SAMPLES = 3  # below this many past incidents an estimate would be a guess dressed as a fact


def format_duration(seconds: float) -> str:
    """Turn seconds into words a person would say: 40 minutes, 3 hours, 2 days."""
    minutes = max(round(seconds / 60), 1)
    if minutes < 90:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    hours = round(seconds / 3600)
    if hours < 48:
        return f"{hours} hours"
    return f"{round(seconds / 86400)} days"


def restoration_estimate(session: Session, service: Service) -> dict | None:
    """The median time past incidents took to resolve: for this service, else its category.

    Returns None when there are fewer than MIN_SAMPLES past incidents to learn from.
    """
    duration = func.extract("epoch", Incident.ended_at - Incident.started_at)
    for scope, condition in (
        ("this service", Incident.service_id == service.id),
        (f"{service.category} services", Service.category == service.category),
    ):
        median, samples = session.execute(
            select(func.percentile_cont(0.5).within_group(duration), func.count())
            .select_from(Incident)
            .join(Service, Service.id == Incident.service_id)
            .where(Incident.ended_at.is_not(None), condition)
        ).one()
        if samples >= MIN_SAMPLES:
            return {
                "median_seconds": float(median),
                "text": format_duration(float(median)),
                "sample_size": samples,
                "scope": scope,
            }
    return None


def _row_to_dict(row) -> dict:
    incident, service, latitude, longitude, people, area_name = row
    people = people or 0
    return {
        "id": incident.id,
        "title": incident.title,
        "service_id": service.id,
        "area_id": incident.area_id or service.area_id,
        "area": area_name,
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


def _attach_confidence(session: Session, incidents: list[dict]) -> list[dict]:
    """Add the weighted confidence (see app/trust.py) to each incident."""
    scores = confidence_scores(session, [i["id"] for i in incidents])
    for incident in incidents:
        score = scores[incident["id"]]
        incident["confidence_score"] = score
        incident["confidence_level"] = level_for(score, incident["confirmed_by"])
    return incidents


def list_incidents(
    session: Session,
    include_restored: bool = False,
    *,
    category: str | None = None,
    area_id: int | None = None,
    service_id: int | None = None,
    stage: Stage | None = None,
    since: datetime | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[dict]:
    """Return incidents, newest first. Latitude and longitude are None without an area."""
    people = _people_count()
    query = (
        select(
            Incident,
            Service,
            func.ST_Y(Area.location),
            func.ST_X(Area.location),
            people.c.people,
            Area.name,
        )
        .join(Service, Incident.service_id == Service.id)
        .outerjoin(Area, INCIDENT_AREA == Area.id)
        .outerjoin(people, people.c.incident_id == Incident.id)
        .order_by(Incident.started_at.desc(), Incident.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if stage is not None:
        query = query.where(Incident.stage == int(stage))
    elif not include_restored:
        query = query.where(Incident.stage != int(Stage.RESTORED))
    if category:
        query = query.where(Service.category == category)
    if area_id is not None:
        query = query.where(INCIDENT_AREA == area_id)
    if service_id is not None:
        query = query.where(Service.id == service_id)
    if since is not None:
        query = query.where(Incident.started_at >= since)
    return _attach_confidence(session, [_row_to_dict(row) for row in session.execute(query)])


def list_services(session: Session) -> list[dict]:
    rows = session.execute(
        select(Service, Area.name)
        .outerjoin(Area, Service.area_id == Area.id)
        .order_by(Service.name)
    )
    return [
        {
            "id": service.id,
            "name": service.name,
            "category": service.category,
            "source": service.source,
            "area_id": service.area_id,
            "area": area_name,
        }
        for service, area_name in rows
    ]


def list_reports(
    session: Session,
    *,
    service_id: int | None = None,
    incident_id: int | None = None,
    since: datetime | None = None,
    limit: int = 200,
    offset: int = 0,
) -> list[dict]:
    """Public reports. Who sent them is never included, only what and where."""
    query = (
        select(Report, func.ST_Y(Report.location), func.ST_X(Report.location))
        .order_by(Report.created_at.desc(), Report.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if service_id is not None:
        query = query.where(Report.service_id == service_id)
    if incident_id is not None:
        query = query.where(Report.incident_id == incident_id)
    if since is not None:
        query = query.where(Report.created_at >= since)
    return [
        {
            "id": report.id,
            "service_id": report.service_id,
            "incident_id": report.incident_id,
            "description": report.description,
            "latitude": latitude,
            "longitude": longitude,
            "created_at": report.created_at.isoformat(),
        }
        for report, latitude, longitude in session.execute(query)
    ]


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
            Area.name,
        )
        .join(Service, Incident.service_id == Service.id)
        .outerjoin(Area, INCIDENT_AREA == Area.id)
        .outerjoin(people, people.c.incident_id == Incident.id)
        .where(Incident.id == incident_id)
    ).first()
    if row is None:
        return None

    detail = _attach_confidence(session, [_row_to_dict(row)])[0]
    detail["municipality"] = (
        session.scalar(select(Area.municipality).where(Area.id == detail["area_id"]))
        if detail["area_id"]
        else None
    )
    detail["logged"] = detail["stage_number"] >= int(Stage.LOGGED)
    detail["report_count"] = (
        session.scalar(
            select(func.count()).select_from(Report).where(Report.incident_id == incident_id)
        )
        or 0
    )
    updates = session.execute(
        select(IncidentUpdate, User.role)
        .outerjoin(User, User.id == IncidentUpdate.user_id)
        .where(IncidentUpdate.incident_id == incident_id)
        .order_by(IncidentUpdate.created_at, IncidentUpdate.id)
    )
    detail["reference_numbers"] = sorted(
        {
            n
            for n in session.scalars(
                select(IncidentUpdate.utility_reference_number).where(
                    IncidentUpdate.incident_id == incident_id,
                    IncidentUpdate.utility_reference_number.is_not(None),
                )
            )
        }
    )
    detail["restoration_estimate"] = (
        None
        if detail["stage"] == "restored"
        else restoration_estimate(
            session, session.get(Service, session.get(Incident, incident_id).service_id)
        )
    )
    detail["history"] = [
        {
            "from_stage": Stage(u.from_stage).name.lower(),
            "to_stage": Stage(u.to_stage).name.lower(),
            "note": u.note,
            "utility_reference_number": u.utility_reference_number,
            "source": u.source,
            "source_label": SOURCES.get(u.source),
            "at": u.created_at.isoformat(),
            "by": ROLE_LABELS.get(role, "an account"),
        }
        for u, role in updates
    ]
    return detail

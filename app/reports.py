"""Crowd reports: a verified person says a service is down at a place."""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import RateLimited, _naive_now
from app.geo import point
from app.models import Incident, Report, Service, User
from app.stages import Stage

# Limits. Each one counts rows in the reports table, so there is no extra bookkeeping.
REPORTS_PER_ACCOUNT_PER_HOUR = 5
REPORTS_PER_ACCOUNT_PER_DAY = 20
REPORTS_PER_IP_PER_HOUR = 10
SAME_SERVICE_COOLDOWN = timedelta(minutes=30)

# A rough box around South Africa. It stops reports from the middle of the ocean.
SA_LAT = (-35.0, -22.0)
SA_LON = (16.0, 33.0)

MAX_DESCRIPTION = 500


class ReportError(Exception):
    """The report was not acceptable. The message is safe to show to the person."""


def _count(session: Session, *conditions) -> int:
    return session.scalar(select(func.count()).select_from(Report).where(*conditions)) or 0


def create_report(
    session: Session,
    user: User,
    service_id: int,
    description: str,
    latitude: float,
    longitude: float,
    ip_hash: str,
    now: datetime | None = None,
) -> Report:
    """Save a report and attach it to the open incident for that service, or start one."""
    now = now or _naive_now()
    description = description.strip()
    if not description:
        raise ReportError("Please say what is wrong.")
    if len(description) > MAX_DESCRIPTION:
        raise ReportError(f"Please keep it under {MAX_DESCRIPTION} characters.")
    if not (SA_LAT[0] <= latitude <= SA_LAT[1] and SA_LON[0] <= longitude <= SA_LON[1]):
        raise ReportError("That location is not in South Africa.")
    service = session.get(Service, service_id)
    if service is None:
        raise ReportError("That service does not exist.")

    hour_ago, day_ago = now - timedelta(hours=1), now - timedelta(days=1)
    if (
        _count(session, Report.user_id == user.id, Report.created_at > hour_ago)
        >= REPORTS_PER_ACCOUNT_PER_HOUR
    ):
        raise RateLimited(3600)
    if (
        _count(session, Report.user_id == user.id, Report.created_at > day_ago)
        >= REPORTS_PER_ACCOUNT_PER_DAY
    ):
        raise RateLimited(86400)
    if (
        _count(session, Report.reporter_hash == ip_hash, Report.created_at > hour_ago)
        >= REPORTS_PER_IP_PER_HOUR
    ):
        raise RateLimited(3600)
    if _count(
        session,
        Report.user_id == user.id,
        Report.service_id == service_id,
        Report.created_at > now - SAME_SERVICE_COOLDOWN,
    ):
        raise RateLimited(int(SAME_SERVICE_COOLDOWN.total_seconds()))

    incident = session.scalar(
        select(Incident)
        .where(Incident.service_id == service_id, Incident.stage != int(Stage.RESOLVED))
        .order_by(Incident.started_at.desc())
    )
    if incident is None:
        incident = Incident(
            service_id=service_id, title=f"{service.name}: reported problem", started_at=now
        )
        session.add(incident)
        session.flush()

    report = Report(
        service_id=service_id,
        incident_id=incident.id,
        user_id=user.id,
        description=description,
        location=point(latitude, longitude),
        reporter_hash=ip_hash,
        created_at=now,
    )
    session.add(report)
    session.commit()
    return report

"""Crowd reports: a verified person says a service is down at a place."""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import RateLimited, _naive_now
from app.clustering import assign_reports
from app.geo import area_for_point, point
from app.models import Report, Service, User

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


def find_by_client_id(session: Session, user: User, client_id: str) -> Report | None:
    """The report this account already saved under that client id, if there is one."""
    return session.scalar(
        select(Report).where(Report.user_id == user.id, Report.client_id == client_id)
    )


def create_report(
    session: Session,
    user: User,
    service_id: int,
    description: str,
    latitude: float,
    longitude: float,
    ip_hash: str,
    now: datetime | None = None,
    client_id: str | None = None,
) -> Report:
    """Save a report and attach it to the open incident for that service, or start one.

    A phone that was offline sends its saved reports later, and it may send one twice. If this
    account already sent a report with the same client_id, that report is returned and nothing
    new is saved. A report that is really new still goes through every limit below, and its
    time is the time the server received it, never a time the phone claims.
    """
    now = now or _naive_now()
    if client_id is not None:
        already = find_by_client_id(session, user, client_id)
        if already is not None:
            return already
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

    area_id = service.area_id
    if area_id is None:
        nearby = area_for_point(session, latitude, longitude)
        area_id = nearby.id if nearby else None

    report = Report(
        service_id=service_id,
        area_id=area_id,
        user_id=user.id,
        description=description,
        location=point(latitude, longitude),
        reporter_hash=ip_hash,
        created_at=now,
        client_id=client_id,
    )
    session.add(report)
    try:
        session.flush()
    except IntegrityError:
        # Two copies of the same report arrived at the same moment. The database kept one.
        session.rollback()
        already = find_by_client_id(session, user, client_id) if client_id else None
        if already is None:
            raise
        return already
    # Group this report with the others about the same service and suburb. This is the only
    # place an incident is born from reports.
    assign_reports(session, service_id, area_id, now)
    session.commit()
    return report

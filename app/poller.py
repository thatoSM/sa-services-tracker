"""Checks public status pages and keeps our incidents in step with them.

It works with pages built on Atlassian Statuspage, which publish /api/v2/status.json.
A service opts in with source="statuspage" and source_ref set to the page's address.
Automatic checks are recorded as "system" accounts. They never count towards the
"confirmed by N people" number, because a status page is not a person.
"""

import logging

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.incidents import advance_stage
from app.models import Incident, IncidentUpdate, Service, User, utc_now
from app.stages import Stage, StageError

log = logging.getLogger("tracker.poller")

OPENER_ID = "system-statuspage-open"  # an account can update an incident once, so opening
CLOSER_ID = "system-statuspage-close"  # and closing use two accounts


def _system_user(session: Session, user_id: str) -> User:
    user = session.get(User, user_id)
    if user is None:
        user = User(
            id=user_id, email=f"{user_id}@system.invalid", role="system", verified_at=utc_now()
        )
        session.add(user)
        session.commit()
    return user


def fetch_status(client: httpx.Client, page_url: str) -> dict | None:
    """Return {"indicator": ..., "description": ...} or None if the page could not be read."""
    if not page_url.startswith("https://"):
        log.warning("Skipping %s: status pages must use https", page_url)
        return None
    try:
        response = client.get(f"{page_url.rstrip('/')}/api/v2/status.json", timeout=10)
        response.raise_for_status()
        status = response.json()["status"]
        return {"indicator": status["indicator"], "description": status["description"]}
    except (httpx.HTTPError, KeyError, ValueError) as error:
        log.warning("Could not read %s: %s", page_url, error)
        return None


def _open_incident(session: Session, service_id: int) -> Incident | None:
    return session.scalar(
        select(Incident)
        .where(Incident.service_id == service_id, Incident.stage != int(Stage.RESTORED))
        .order_by(Incident.started_at.desc())
    )


def _opened_by_poller(session: Session, incident_id: int) -> bool:
    return (
        session.scalar(
            select(IncidentUpdate.id).where(
                IncidentUpdate.incident_id == incident_id, IncidentUpdate.user_id == OPENER_ID
            )
        )
        is not None
    )


def poll_service(session: Session, client: httpx.Client, service: Service) -> str:
    """Check one service. Returns what happened: opened, restored, unchanged or unreadable."""
    status = fetch_status(client, service.source_ref or "")
    if status is None:
        return "unreadable"

    incident = _open_incident(session, service.id)
    if status["indicator"] != "none":
        if incident is not None:
            return "unchanged"
        incident = Incident(
            service_id=service.id,
            area_id=service.area_id,
            title=f"{service.name}: {status['description']}",
        )
        session.add(incident)
        session.commit()
        opener = _system_user(session, OPENER_ID)
        advance_stage(
            session,
            incident.id,
            opener.id,
            Stage.LOGGED,
            "Reported by the service's own status page.",
            source="statuspage",
        )
        return "opened"

    if incident is not None and _opened_by_poller(session, incident.id):
        closer = _system_user(session, CLOSER_ID)
        try:
            advance_stage(
                session,
                incident.id,
                closer.id,
                Stage.RESTORED,
                "The status page says all systems are working.",
                source="statuspage",
            )
        except StageError as error:
            log.warning("Could not resolve incident %s: %s", incident.id, error)
            return "unchanged"
        return "restored"
    return "unchanged"


def poll_all(session: Session, client: httpx.Client) -> dict[str, int]:
    """Check every status-page service. Returns how many of each outcome happened."""
    counts: dict[str, int] = {}
    services = session.scalars(select(Service).where(Service.source == "statuspage")).all()
    for service in services:
        outcome = poll_service(session, client, service)
        counts[outcome] = counts.get(outcome, 0) + 1
    return counts


def run_once() -> dict[str, int]:
    """Open a database session and poll everything once."""
    from app.db import SessionLocal

    with SessionLocal() as session, httpx.Client() as client:
        return poll_all(session, client)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(run_once())

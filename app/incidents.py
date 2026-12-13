"""The only place an incident's stage is allowed to change."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Incident, IncidentUpdate, User, utc_now
from app.stages import Stage, StageError

UPDATES_PER_ACCOUNT_PER_HOUR = 20
MAX_NOTE = 500


def advance_stage(
    session: Session,
    incident_id: int,
    user_id: str,
    new_stage: Stage,
    note: str | None = None,
) -> Incident:
    """Move an incident forward and record who did it, in one transaction.

    The incident row and the new IncidentUpdate row are saved together or not at
    all. Stages only move forward, and each account can update an incident once.
    Only verified accounts can update, so a pile of throwaway names cannot fake confidence.
    """
    user = session.get(User, user_id)
    if user is None or user.verified_at is None:
        raise StageError("Only verified accounts can update an incident.")

    incident = session.get(Incident, incident_id)
    if incident is None:
        raise StageError(f"Incident {incident_id} does not exist.")

    new_stage = Stage(new_stage)
    if note is not None and len(note) > MAX_NOTE:
        raise StageError(f"Please keep the note under {MAX_NOTE} characters.")
    recent = session.scalar(
        select(func.count())
        .select_from(IncidentUpdate)
        .where(
            IncidentUpdate.user_id == user_id,
            IncidentUpdate.created_at > utc_now().replace(tzinfo=None) - timedelta(hours=1),
        )
    )
    if user.role != "system" and recent >= UPDATES_PER_ACCOUNT_PER_HOUR:
        raise StageError("You are updating too fast. Please wait a while.")
    if new_stage <= incident.stage:
        raise StageError(
            f"Stage can only move forward. It is {Stage(incident.stage).name} "
            f"and cannot go to {new_stage.name}."
        )

    session.add(
        IncidentUpdate(
            incident_id=incident.id,
            user_id=user_id,
            from_stage=incident.stage,
            to_stage=int(new_stage),
            note=note,
        )
    )
    incident.stage = int(new_stage)
    if new_stage == Stage.RESOLVED:
        incident.ended_at = utc_now()

    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise StageError("This account has already updated this incident.") from error
    return incident


def confidence(session: Session, incident_id: int) -> int:
    """Count the distinct verified people who updated this incident. Automatic checks do not count."""
    count = session.scalar(
        select(func.count(func.distinct(IncidentUpdate.user_id)))
        .join(User, User.id == IncidentUpdate.user_id)
        .where(
            IncidentUpdate.incident_id == incident_id,
            User.verified_at.is_not(None),
            User.role != "system",
        )
    )
    return count or 0


def confidence_label(count: int) -> str:
    """Text for the UI. It never says official, because these are user reports."""
    return f"confirmed by {count} {'person' if count == 1 else 'people'}"

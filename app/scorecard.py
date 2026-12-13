"""How quickly each municipality's accounts respond to confirmed incidents.

A "response" is an update from an account marked as a municipality account. Many
municipalities may not use this site at all, so a low score can mean they are not on it,
not that they are not working. The page says so.
"""

from datetime import datetime, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import _naive_now
from app.models import Area, Incident, IncidentUpdate, Service, User
from app.queries import INCIDENT_AREA, format_duration
from app.stages import Stage

WINDOW_DAYS = 90
MIN_SAMPLES = 3


def _median_text(values: list[float]) -> str:
    if len(values) < MIN_SAMPLES:
        return "not enough data"
    return format_duration(median(values))


def municipality_scorecards(
    session: Session, now: datetime | None = None, window_days: int = WINDOW_DAYS
) -> list[dict]:
    now = now or _naive_now()
    since = now - timedelta(days=window_days)

    rows = session.execute(
        select(Incident, Area.municipality)
        .join(Service, Service.id == Incident.service_id)
        .join(Area, Area.id == INCIDENT_AREA)
        .where(
            Area.municipality.is_not(None),
            Incident.stage >= int(Stage.CONFIRMED),
            Incident.started_at > since,
        )
    ).all()

    first_response = dict(
        session.execute(
            select(IncidentUpdate.incident_id, IncidentUpdate.created_at)
            .join(User, User.id == IncidentUpdate.user_id)
            .where(User.role == "municipality")
            .order_by(IncidentUpdate.created_at)
        ).all()[::-1]  # reversed so the earliest update for each incident wins in dict()
    )

    cards: dict[str, dict] = {}
    for incident, municipality in rows:
        card = cards.setdefault(
            municipality,
            {
                "municipality": municipality,
                "incidents": 0,
                "responded": 0,
                "resolved": 0,
                "response_seconds": [],
                "restoration_seconds": [],
            },
        )
        card["incidents"] += 1
        if incident.ended_at is not None:
            card["resolved"] += 1
            card["restoration_seconds"].append(
                (incident.ended_at - incident.started_at).total_seconds()
            )
        responded_at = first_response.get(incident.id)
        if responded_at is not None:
            card["responded"] += 1
            card["response_seconds"].append(
                max((responded_at - incident.started_at).total_seconds(), 0)
            )

    result = []
    for card in sorted(cards.values(), key=lambda c: c["municipality"]):
        total = card["incidents"]
        result.append(
            {
                "municipality": card["municipality"],
                "window_days": window_days,
                "incidents": total,
                "responded": card["responded"],
                "response_percent": round(100 * card["responded"] / total),
                "resolved_percent": round(100 * card["resolved"] / total),
                "median_response": _median_text(card["response_seconds"]),
                "median_restoration": _median_text(card["restoration_seconds"]),
            }
        )
    return result

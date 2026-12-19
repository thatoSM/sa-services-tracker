"""How much each account's word counts towards an incident's confidence.

"Confirmed by N people" is always a plain count of distinct verified people. Confidence is a
second number that gives more weight to accounts with a track record:

    weight = 0.2 (a brand-new verified account)
           + up to 0.4 for account age (full after 30 days since verifying)
           + up to 0.4 for past confirmed reports (full after 5)

so a weight runs from 0.2 to 1.0. A municipality account counts 1.0. Automatic checks count 0.
A past report is "confirmed" when its incident was logged by a different verified person.

Why it is built this way: making many new accounts is cheap, so new accounts count for little.
An incident can only be updated by four people at most (one update per account, four stages after
"reported"), so four brand-new accounts add up to 0.8, which is "low". It takes either time or a
record of being right to get higher, and "high" needs both. This slows down fake confidence. It
does not stop a patient person with many real email addresses. The checks behind these numbers
are in docs/TUNING.md.
"""

from datetime import datetime

from sqlalchemy import and_, exists, func, select
from sqlalchemy.orm import Session, aliased

from app.auth import _naive_now
from app.models import Incident, IncidentUpdate, Report, User
from app.stages import Stage

BASE_WEIGHT = 0.2
AGE_BONUS = 0.4
AGE_FULL_DAYS = 30
HISTORY_BONUS = 0.4
HISTORY_FULL_REPORTS = 5
MUNICIPALITY_WEIGHT = 1.0

LOW_BELOW = 1.5
HIGH_FROM = 3.5


def weight_for(user: User, confirmed_reports: int, now: datetime) -> float:
    """The weight of one account, between 0 and 1."""
    if user.role == "system" or user.verified_at is None:
        return 0.0
    if user.role == "municipality":
        return MUNICIPALITY_WEIGHT
    age_days = max((now - user.verified_at).total_seconds() / 86400, 0)
    age = min(age_days / AGE_FULL_DAYS, 1) * AGE_BONUS
    history = min(confirmed_reports / HISTORY_FULL_REPORTS, 1) * HISTORY_BONUS
    return round(BASE_WEIGHT + age + history, 3)


def confirmed_report_counts(session: Session, user_ids: list[str]) -> dict[str, int]:
    """For each user, how many of their reports landed in an incident someone else logged."""
    if not user_ids:
        return {}
    other = aliased(IncidentUpdate)
    other_user = aliased(User)
    backed_by_someone_else = exists().where(
        and_(
            other.incident_id == Incident.id,
            other.user_id != Report.user_id,
            other_user.id == other.user_id,
            other_user.verified_at.is_not(None),
            other_user.role != "system",
        )
    )
    rows = session.execute(
        select(Report.user_id, func.count(func.distinct(Report.id)))
        .join(Incident, Incident.id == Report.incident_id)
        .where(
            Report.user_id.in_(user_ids),
            Incident.stage >= int(Stage.LOGGED),
            backed_by_someone_else,
        )
        .group_by(Report.user_id)
    )
    return dict(rows.all())


def level_for(score: float, people: int) -> str | None:
    """low, medium or high. None when no person has confirmed it yet."""
    if people == 0:
        return None
    if score < LOW_BELOW:
        return "low"
    return "high" if score >= HIGH_FROM else "medium"


def confidence_scores(
    session: Session, incident_ids: list[int], now: datetime | None = None
) -> dict[int, float]:
    """The weighted confidence of each incident: the sum of its distinct verified people's weights."""
    if not incident_ids:
        return {}
    now = now or _naive_now()
    pairs = session.execute(
        select(IncidentUpdate.incident_id, User)
        .join(User, User.id == IncidentUpdate.user_id)
        .where(
            IncidentUpdate.incident_id.in_(incident_ids),
            User.verified_at.is_not(None),
            User.role != "system",
        )
        .distinct()
    ).all()
    users = {user.id: user for _, user in pairs}
    counts = confirmed_report_counts(session, list(users))
    weights = {uid: weight_for(user, counts.get(uid, 0), now) for uid, user in users.items()}
    scores: dict[int, float] = {}
    for incident_id, user in pairs:
        scores[incident_id] = scores.get(incident_id, 0.0) + weights[user.id]
    return {i: round(scores.get(i, 0.0), 2) for i in incident_ids}

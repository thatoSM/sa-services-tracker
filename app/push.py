"""Free web push alerts. Opt-in, one browser per suburb, sent when a stage changes.

Nothing here talks to a paid service. The browser's own push service (Google, Mozilla, Apple or
Microsoft) carries the message, and we sign it with our own VAPID key pair.
"""

import base64
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid
from pywebpush import WebPushException, webpush
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import config
from app.auth import _naive_now
from app.models import Area, Incident, PushSubscription
from app.stages import Stage, stage_label

log = logging.getLogger(__name__)

SUBSCRIBES_PER_IP_PER_HOUR = 20
AREAS_PER_BROWSER = 10
TTL_SECONDS = 6 * 3600  # a phone that is offline for longer than this misses the alert

# We only ever post to the browsers' own push services. Without this list anyone could make the
# server send requests to any address they like.
ALLOWED_PUSH_HOSTS = (
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    "push.services.mozilla.com",
    "web.push.apple.com",
    "push.apple.com",
    "notify.windows.com",
)


_RAW_POINT = (serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


class PushError(Exception):
    """Raised when a subscribe request is not allowed."""


def enabled() -> bool:
    """Alerts are on only when both halves of the VAPID key pair are set."""
    return bool(config.VAPID_PUBLIC_KEY and config.VAPID_PRIVATE_KEY)


def generate_keys() -> tuple[str, str]:
    """Make a new VAPID pair as (public, private), both url-safe base64 with no padding."""
    vapid = Vapid()
    vapid.generate_keys()
    private = vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
    public = vapid.public_key.public_bytes(*_RAW_POINT)
    return _b64(public), _b64(private)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64_length_ok(text: str, low: int, high: int) -> bool:
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except ValueError:
        return False
    return low <= len(raw) <= high


def check_endpoint(endpoint: str) -> None:
    """Allow only https addresses on a known browser push service."""
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    known = any(host == h or host.endswith("." + h) for h in ALLOWED_PUSH_HOSTS)
    if parts.scheme != "https" or parts.port not in (None, 443) or not known or parts.username:
        raise PushError("That is not a push address from a known browser.")


def subscribe(
    session: Session, endpoint: str, p256dh: str, auth: str, area_id: int, ip_hash: str
) -> None:
    """Remember that this browser wants alerts about this suburb. Doing it twice is harmless."""
    check_endpoint(endpoint)
    if not _b64_length_ok(p256dh, 65, 65) or not _b64_length_ok(auth, 16, 16):
        raise PushError("The browser's push keys look wrong.")
    if session.get(Area, area_id) is None:
        raise PushError("That suburb does not exist.")

    existing = session.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == endpoint, PushSubscription.area_id == area_id
        )
    )
    if existing:
        existing.p256dh, existing.auth = p256dh, auth  # browsers can rotate their keys
        session.commit()
        return

    hour_ago = _naive_now() - timedelta(hours=1)
    recent = session.scalar(
        select(func.count())
        .select_from(PushSubscription)
        .where(PushSubscription.ip_hash == ip_hash, PushSubscription.created_at > hour_ago)
    )
    if recent >= SUBSCRIBES_PER_IP_PER_HOUR:
        raise PushError("Too many sign-ups from here. Please try again later.")
    mine = session.scalar(
        select(func.count())
        .select_from(PushSubscription)
        .where(PushSubscription.endpoint == endpoint)
    )
    if mine >= AREAS_PER_BROWSER:
        raise PushError(f"You can follow at most {AREAS_PER_BROWSER} suburbs. Stop one first.")

    session.add(
        PushSubscription(
            endpoint=endpoint, p256dh=p256dh, auth=auth, area_id=area_id, ip_hash=ip_hash
        )
    )
    session.commit()


def unsubscribe(session: Session, endpoint: str, area_id: int | None = None) -> int:
    """Stop alerts for one suburb, or for all of them. Returns how many suburbs are still followed."""
    stmt = delete(PushSubscription).where(PushSubscription.endpoint == endpoint)
    if area_id is not None:
        stmt = stmt.where(PushSubscription.area_id == area_id)
    session.execute(stmt)
    session.commit()
    return session.scalar(
        select(func.count()).select_from(PushSubscription).where(PushSubscription.endpoint == endpoint)
    )


def is_subscribed(session: Session, endpoint: str, area_id: int) -> bool:
    return (
        session.scalar(
            select(PushSubscription.id).where(
                PushSubscription.endpoint == endpoint, PushSubscription.area_id == area_id
            )
        )
        is not None
    )


def build_message(incident: Incident, area_name: str, people: int) -> dict:
    """The text of one alert. It says who confirmed it and never calls itself official."""
    stage = stage_label(incident.stage)
    who = f"confirmed by {people} {'person' if people == 1 else 'people'}"
    return {
        "title": f"{incident.title} in {area_name}",
        "body": f"Now: {stage} ({who}). Reports from the public.",
        "url": f"/incidents/{incident.id}",
        "tag": f"incident-{incident.id}",
    }


def send_one(sub: dict, message: dict) -> bool:
    """Send one alert. Returns False when the browser says the subscription is gone for good."""
    try:
        webpush(
            subscription_info={
                "endpoint": sub["endpoint"],
                "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]},
            },
            data=json.dumps(message),
            vapid_private_key=config.VAPID_PRIVATE_KEY,
            vapid_claims={"sub": config.VAPID_SUBJECT},
            ttl=TTL_SECONDS,
            headers={"Topic": f"incident-{message['incident_id']}"[:32]},
            timeout=10,
        )
        return True
    except WebPushException as error:
        status = getattr(error.response, "status_code", None)
        if status in (404, 410):
            return False
        log.warning("push failed (%s): %s", status, error)
    except Exception as error:  # a broken subscription must never stop the others
        log.warning("push failed: %s", error)
    return True


def send_all(subs: list[dict], message: dict) -> list[str]:
    """Send to everyone. Returns the endpoints that are gone and should be forgotten."""
    return [sub["endpoint"] for sub in subs if not send_one(sub, message)]


def forget(session: Session, endpoints: list[str]) -> None:
    if endpoints:
        session.execute(delete(PushSubscription).where(PushSubscription.endpoint.in_(endpoints)))
        session.commit()


_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="push")


def _background(subs: list[dict], message: dict) -> None:
    from app.db import SessionLocal

    dead = send_all(subs, message)
    with SessionLocal() as session:
        forget(session, dead)


def run_in_background(subs: list[dict], message: dict) -> None:
    """Send without making the person who changed the stage wait. Tests replace this."""
    _pool.submit(_background, subs, message)


def notify_stage_change(session: Session, incident: Incident, people: int) -> int:
    """Tell everyone following this suburb that the stage moved. Never raises. Returns how many."""
    if not enabled() or incident.stage == Stage.REPORTED:
        return 0
    try:
        area_id = incident.area_id or (incident.service.area_id if incident.service else None)
        if area_id is None:
            return 0
        area = session.get(Area, area_id)
        rows = session.execute(
            select(PushSubscription.endpoint, PushSubscription.p256dh, PushSubscription.auth).where(
                PushSubscription.area_id == area_id
            )
        ).all()
        if not rows:
            return 0
        subs = [{"endpoint": r[0], "p256dh": r[1], "auth": r[2]} for r in rows]
        message = build_message(incident, area.name, people)
        message["incident_id"] = incident.id
        run_in_background(subs, message)
        return len(subs)
    except Exception as error:
        log.warning("could not queue push alerts: %s", error)
        return 0

"""Magic-link sign-in. No passwords: owning the email address is the proof."""

import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config
from app.models import MagicLink, User, utc_now
from app.web import get_db

LINK_LIFETIME = timedelta(minutes=15)
SESSION_LIFETIME_SECONDS = 30 * 24 * 3600
COOKIE_NAME = "session"

# Limits on asking for sign-in links. They count rows in magic_links, so nothing else is stored.
LINKS_PER_EMAIL_PER_HOUR = 3
LINKS_PER_IP_PER_HOUR = 10

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(Exception):
    """The link or the email was not acceptable."""


class RateLimited(Exception):
    """Too many requests. retry_after is a number of seconds."""

    def __init__(self, retry_after: int):
        super().__init__(f"Too many requests. Try again in {retry_after} seconds.")
        self.retry_after = retry_after


def _naive_now() -> datetime:
    """The database stores UTC times without a timezone, so compare like with like."""
    return utc_now().replace(tzinfo=None)


def hash_ip(ip: str) -> str:
    """Hash an IP address so we can count requests without keeping the address itself."""
    return hashlib.sha256(f"{config.SECRET_KEY}:{ip}".encode()).hexdigest()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_email(email: str) -> str:
    cleaned = email.strip().lower()
    if len(cleaned) > 254 or not EMAIL_PATTERN.match(cleaned):
        raise AuthError("That does not look like an email address.")
    return cleaned


def create_magic_link(session: Session, email: str, ip_hash: str, now: datetime | None = None) -> str:
    """Make a one-time token for this email and return it. The caller emails it, never shows it."""
    now = now or _naive_now()
    address = normalize_email(email)
    since = now - timedelta(hours=1)

    from_this_ip = session.scalar(
        select(func.count()).select_from(MagicLink).where(
            MagicLink.ip_hash == ip_hash, MagicLink.created_at > since
        )
    )
    if from_this_ip >= LINKS_PER_IP_PER_HOUR:
        raise RateLimited(3600)

    user = session.scalar(select(User).where(User.email == address))
    if user is None:
        user = User(id=uuid.uuid4().hex, email=address)
        session.add(user)
        session.flush()

    for_this_email = session.scalar(
        select(func.count()).select_from(MagicLink).where(
            MagicLink.user_id == user.id, MagicLink.created_at > since
        )
    )
    if for_this_email >= LINKS_PER_EMAIL_PER_HOUR:
        raise RateLimited(3600)

    token = secrets.token_urlsafe(32)
    session.add(
        MagicLink(
            user_id=user.id,
            token_hash=hash_token(token),
            ip_hash=ip_hash,
            created_at=now,
            expires_at=now + LINK_LIFETIME,
        )
    )
    session.commit()
    return token


def use_magic_link(session: Session, token: str, now: datetime | None = None) -> User:
    """Check a token, burn it, and mark the account verified."""
    now = now or _naive_now()
    link = session.scalar(select(MagicLink).where(MagicLink.token_hash == hash_token(token)))
    if link is None or link.used_at is not None or link.expires_at < now:
        raise AuthError("This sign-in link is not valid any more. Ask for a new one.")

    link.used_at = now
    user = session.get(User, link.user_id)
    if user.verified_at is None:
        user.verified_at = now
    session.commit()
    return user


# ---------- Cookie session ----------


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(config.SECRET_KEY, salt="session")


def make_session_cookie(user: User) -> str:
    return _serializer().dumps(user.id)


def user_from_cookie(session: Session, cookie: str | None) -> User | None:
    if not cookie:
        return None
    try:
        user_id = _serializer().loads(cookie, max_age=SESSION_LIFETIME_SECONDS)
    except (BadSignature, SignatureExpired):
        return None
    user = session.get(User, user_id)
    return user if user and user.verified_at else None


def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """The signed-in, verified user, or None."""
    return user_from_cookie(db, request.cookies.get(COOKIE_NAME))


def require_user(user: User | None = Depends(current_user)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Please sign in first.")
    return user


def client_ip_hash(request: Request) -> str:
    host = request.client.host if request.client else "unknown"
    return hash_ip(host)

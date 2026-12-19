from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import auth, config, push
from app.web import BASE_DIR, get_db

router = APIRouter()


class Keys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class SubscribeIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: Keys
    area_id: int


class UnsubscribeIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    area_id: int | None = None  # leave out to stop every suburb for this browser


class StatusIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    area_id: int


def _need_keys() -> None:
    if not push.enabled():
        raise HTTPException(status_code=503, detail="Push alerts are not switched on for this site.")


@router.get("/api/push/public-key")
def public_key() -> dict:
    """The key a browser needs to subscribe. 503 when alerts are switched off."""
    _need_keys()
    return {"public_key": config.VAPID_PUBLIC_KEY}


@router.post("/api/push/subscribe", status_code=201)
def subscribe(data: SubscribeIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """Follow a suburb. No account needed. Alerts say who confirmed, and are not official."""
    _need_keys()
    try:
        push.subscribe(
            db, data.endpoint, data.keys.p256dh, data.keys.auth, data.area_id,
            auth.client_ip_hash(request),
        )
    except push.PushError as error:
        too_many = "Too many" in str(error)
        raise HTTPException(status_code=429 if too_many else 400, detail=str(error)) from error
    return {"subscribed": True}


@router.post("/api/push/unsubscribe")
def unsubscribe(data: UnsubscribeIn, db: Session = Depends(get_db)) -> dict:
    """Stop alerts. Returns how many suburbs this browser still follows."""
    return {"still_following": push.unsubscribe(db, data.endpoint, data.area_id)}


@router.post("/api/push/status")
def status(data: StatusIn, db: Session = Depends(get_db)) -> dict:
    """Is this browser following this suburb? (POST so the address stays out of server logs.)"""
    return {"subscribed": push.is_subscribed(db, data.endpoint, data.area_id)}


@router.get("/push-sw.js", include_in_schema=False)
def push_service_worker() -> FileResponse:
    """The alert handler as its own worker, used only when the site has no other service worker.

    It must be served from the site root so it can cover every page. The offline (PWA) worker
    loads /static/push-sw.js with importScripts instead.
    """
    return FileResponse(
        BASE_DIR / "static" / "push-sw.js",
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache"},
    )

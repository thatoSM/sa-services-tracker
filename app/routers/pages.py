from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import queries
from app.auth import current_user
from app.models import User
from app.web import get_db, templates

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def home(
    request: Request,
    db: Session = Depends(get_db),
    user: User | None = Depends(current_user),
):
    """Map plus list. The list is built on the server so it works without JavaScript."""
    return templates.TemplateResponse(
        request, "index.html", {"incidents": queries.list_incidents(db), "user": user}
    )


@router.get("/lite", response_class=HTMLResponse)
def lite(request: Request, db: Session = Depends(get_db)):
    """A plain page with no map, no JavaScript and almost no CSS, for slow or costly data."""
    return templates.TemplateResponse(
        request, "lite.html", {"incidents": queries.list_incidents(db)}
    )


@router.get("/incidents/{incident_id}", response_class=HTMLResponse)
def history(
    request: Request,
    incident_id: int,
    db: Session = Depends(get_db),
    user: User | None = Depends(current_user),
):
    """One incident and every stage change it went through."""
    found = queries.get_incident(db, incident_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return templates.TemplateResponse(request, "incident.html", {"incident": found, "user": user})

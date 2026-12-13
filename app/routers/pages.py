from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import queries
from app.auth import current_user, require_user
from app.howto import how_to_report
from app.incidents import SOURCES, advance_stage
from app.models import IncidentUpdate, User
from app.stages import Stage, StageError
from app.web import get_db, templates

router = APIRouter()


def incident_context(
    db: Session, incident: dict, user: User | None, error: str | None = None
) -> dict:
    """What the incident page needs, including which stage buttons this person may press."""
    next_stages = []
    if user is not None and incident["stage_number"] < int(Stage.RESTORED):
        already = db.scalar(
            select(IncidentUpdate.id).where(
                IncidentUpdate.incident_id == incident["id"], IncidentUpdate.user_id == user.id
            )
        )
        if already is None:
            next_stages = [
                {"number": int(s), "name": s.name.lower()}
                for s in Stage
                if int(s) > incident["stage_number"]
            ]
    return {
        "incident": incident,
        "user": user,
        "next_stages": next_stages,
        "sources": SOURCES,
        "howto": how_to_report(incident["category"], incident.get("municipality")),
        "error": error,
    }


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
    return templates.TemplateResponse(request, "incident.html", incident_context(db, found, user))


@router.post("/incidents/{incident_id}/stage", response_class=HTMLResponse)
def move_stage(
    request: Request,
    incident_id: int,
    stage: int = Form(...),
    note: str = Form(""),
    utility_reference_number: str = Form(""),
    source: str = Form("own_observation"),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """Move an incident forward. The only way a stage changes is advance_stage()."""
    if queries.get_incident(db, incident_id) is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    error = None
    try:
        if source == "statuspage":
            raise StageError("Only the automatic status check can use that source.")
        advance_stage(
            db,
            incident_id,
            user.id,
            Stage(stage),
            note.strip() or None,
            utility_reference_number=utility_reference_number,
            source=source,
        )
    except StageError as problem:
        error = str(problem)
    except ValueError:
        error = "That is not a stage."
    found = queries.get_incident(db, incident_id)
    return templates.TemplateResponse(
        request,
        "incident.html",
        incident_context(db, found, user, error),
        status_code=400 if error else 200,
    )

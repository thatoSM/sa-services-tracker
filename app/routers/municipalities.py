from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import scorecard
from app.auth import current_user
from app.models import User
from app.web import get_db, templates

router = APIRouter()


@router.get("/api/municipalities")
def api_municipalities(db: Session = Depends(get_db)) -> list[dict]:
    """Response scorecard for each municipality, last 90 days."""
    return scorecard.municipality_scorecards(db)


@router.get("/municipalities", response_class=HTMLResponse)
def municipalities_page(
    request: Request, db: Session = Depends(get_db), user: User | None = Depends(current_user)
):
    return templates.TemplateResponse(
        request,
        "municipalities.html",
        {"cards": scorecard.municipality_scorecards(db), "user": user},
    )

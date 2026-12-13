from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app import reliability
from app.auth import current_user
from app.models import Area, User
from app.web import get_db, templates

router = APIRouter()


@router.get("/api/areas")
def api_areas(db: Session = Depends(get_db)) -> list[dict]:
    """Every area with its reliability record for the last 90 days."""
    return reliability.all_area_records(db)


@router.get("/api/areas/{area_id}")
def api_area(area_id: int, db: Session = Depends(get_db)) -> dict:
    area = db.get(Area, area_id)
    if area is None:
        raise HTTPException(status_code=404, detail="Area not found")
    return reliability.area_record(db, area)


@router.get("/areas", response_class=HTMLResponse)
def areas_page(
    request: Request, db: Session = Depends(get_db), user: User | None = Depends(current_user)
):
    return templates.TemplateResponse(
        request, "areas.html", {"records": reliability.all_area_records(db), "user": user}
    )


@router.get("/areas/{area_id}", response_class=HTMLResponse)
def area_page(
    request: Request,
    area_id: int,
    db: Session = Depends(get_db),
    user: User | None = Depends(current_user),
):
    area = db.get(Area, area_id)
    if area is None:
        raise HTTPException(status_code=404, detail="Area not found")
    return templates.TemplateResponse(
        request, "area.html", {"record": reliability.area_record(db, area), "user": user}
    )

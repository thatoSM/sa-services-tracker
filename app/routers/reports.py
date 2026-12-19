from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import auth
from app.models import Service, User
from app.reports import MAX_DESCRIPTION, ReportError, create_report, find_by_client_id
from app.web import get_db, templates

router = APIRouter()


class ReportIn(BaseModel):
    service_id: int
    description: str = Field(max_length=MAX_DESCRIPTION)
    latitude: float
    longitude: float
    # Made once by the phone for each report, so a resend is saved only once.
    client_id: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


def _submit(db, user, request, data: ReportIn):
    try:
        return create_report(
            db,
            user,
            data.service_id,
            data.description,
            data.latitude,
            data.longitude,
            auth.client_ip_hash(request),
            client_id=data.client_id,
        )
    except ReportError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except auth.RateLimited as error:
        raise HTTPException(
            status_code=429,
            detail="You are reporting too fast. Please wait before sending another.",
            headers={"Retry-After": str(error.retry_after)},
        ) from error


@router.post("/api/reports", status_code=201)
def post_report(
    data: ReportIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(auth.require_user),
) -> dict:
    """Send a report. You must be signed in. Returns the new report and its incident.

    If you send the same client_id again, nothing new is saved. You get the first report back
    with duplicate set to true and status 200. The limits still apply to every new report.
    """
    duplicate = data.client_id is not None and find_by_client_id(db, user, data.client_id) is not None
    report = _submit(db, user, request, data)
    if duplicate:
        response.status_code = 200
    return {"report_id": report.id, "incident_id": report.incident_id, "duplicate": duplicate}


@router.get("/report", response_class=HTMLResponse)
def report_form(
    request: Request,
    db: Session = Depends(get_db),
    user: User | None = Depends(auth.current_user),
):
    services = db.scalars(select(Service).order_by(Service.name)).all()
    return templates.TemplateResponse(request, "report.html", {"user": user, "services": services})


@router.post("/report", response_class=HTMLResponse)
def report_submit(
    request: Request,
    service_id: int = Form(...),
    description: str = Form(...),
    latitude: float = Form(...),
    longitude: float = Form(...),
    db: Session = Depends(get_db),
    user: User = Depends(auth.require_user),
):
    services = db.scalars(select(Service).order_by(Service.name)).all()
    data = ReportIn(
        service_id=service_id,
        description=description[: MAX_DESCRIPTION + 1],
        latitude=latitude,
        longitude=longitude,
    )
    try:
        report = _submit(db, user, request, data)
    except HTTPException as error:
        return templates.TemplateResponse(
            request,
            "report.html",
            {"user": user, "services": services, "error": error.detail},
            status_code=error.status_code,
            headers=error.headers,
        )
    return templates.TemplateResponse(
        request, "report.html", {"user": user, "services": services, "done": report.incident_id}
    )

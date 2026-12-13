from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import queries
from app.stages import Stage
from app.web import get_db

router = APIRouter(prefix="/api", tags=["open data"])

Limit = Query(200, ge=1, le=500, description="How many rows to return (1 to 500).")
Offset = Query(0, ge=0, description="How many rows to skip, for paging.")


@router.get("/incidents")
def incidents(
    include_restored: bool = False,
    category: str | None = Query(None, description="For example electricity or water."),
    area_id: int | None = None,
    service_id: int | None = None,
    stage: str | None = Query(None, description="reported, logged, fault_finding, technicians_fixing or restored."),
    since: datetime | None = Query(
        None, description="Only incidents that started at or after this time."
    ),
    limit: int = Limit,
    offset: int = Offset,
    db: Session = Depends(get_db),
) -> list[dict]:
    """List incidents, newest first. Restored ones are hidden unless you ask for them."""
    wanted = None
    if stage is not None:
        try:
            wanted = Stage[stage.upper()]
        except KeyError:
            raise HTTPException(
                status_code=422, detail="stage must be reported, logged, fault_finding, technicians_fixing or restored"
            )
    return queries.list_incidents(
        db,
        include_restored,
        category=category,
        area_id=area_id,
        service_id=service_id,
        stage=wanted,
        since=since,
        limit=limit,
        offset=offset,
    )


@router.get("/incidents/{incident_id}")
def incident(incident_id: int, db: Session = Depends(get_db)) -> dict:
    """One incident with its stage history and restoration estimate."""
    found = queries.get_incident(db, incident_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return found


@router.get("/services")
def services(db: Session = Depends(get_db)) -> list[dict]:
    """Every service we track."""
    return queries.list_services(db)


@router.get("/reports")
def reports(
    service_id: int | None = None,
    incident_id: int | None = None,
    since: datetime | None = None,
    limit: int = Limit,
    offset: int = Offset,
    db: Session = Depends(get_db),
) -> list[dict]:
    """Public reports, newest first. They never include who sent them."""
    return queries.list_reports(
        db, service_id=service_id, incident_id=incident_id, since=since, limit=limit, offset=offset
    )

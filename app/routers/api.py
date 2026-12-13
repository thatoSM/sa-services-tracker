from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import queries
from app.web import get_db

router = APIRouter(prefix="/api")


@router.get("/incidents")
def incidents(include_resolved: bool = False, db: Session = Depends(get_db)) -> list[dict]:
    """List incidents. Resolved ones are hidden unless include_resolved=true."""
    return queries.list_incidents(db, include_resolved)


@router.get("/incidents/{incident_id}")
def incident(incident_id: int, db: Session = Depends(get_db)) -> dict:
    """One incident with its stage history."""
    found = queries.get_incident(db, incident_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return found

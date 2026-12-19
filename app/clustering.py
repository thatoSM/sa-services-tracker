"""Grouping reports into incidents by place and time.

Reports about the same service in the same suburb are grouped like this:
1. Time: sort them by time. A gap of more than CLUSTER_GAP between two neighbouring reports
   starts a new group, so a fault today and a fault next week never merge.
2. Place: inside each time group, PostGIS ST_ClusterDBSCAN joins reports that are close together
   (a chain of reports each within CLUSTER_RADIUS of the next is one cluster).
Each cluster is one incident. A cluster that already has an open incident keeps it, and a cluster
with none gets a new one. A restored incident is never reopened by a later report.
"""

from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Incident, Report, Service
from app.stages import Stage

# Both numbers were checked on made-up outages. See docs/TUNING.md for the reasons.
CLUSTER_GAP = timedelta(hours=6)
LOOKBACK = timedelta(days=7)

# Distance is measured in web-mercator units (EPSG:3857). At South African latitudes those
# stretch ground distance by about 15%, so 2000 here means roughly 1.7 km on the ground.
CLUSTER_RADIUS = 2000

CLUSTER_SQL = text(
    """
    WITH ordered AS (
        SELECT id, incident_id, created_at, location,
               created_at - LAG(created_at) OVER (ORDER BY created_at, id) AS gap
        FROM reports
        WHERE service_id = :service_id
          AND area_id IS NOT DISTINCT FROM CAST(:area_id AS INTEGER)
          AND created_at > :since
    ),
    sessions AS (
        SELECT *,
               SUM(CASE WHEN gap IS NULL OR gap > make_interval(secs => :gap_seconds)
                        THEN 1 ELSE 0 END) OVER (ORDER BY created_at, id) AS session_no
        FROM ordered
    )
    SELECT id, incident_id, created_at, session_no,
           ST_ClusterDBSCAN(ST_Transform(location, 3857), eps := :radius, minpoints := 1)
               OVER (PARTITION BY session_no) AS cluster_no
    FROM sessions
    ORDER BY created_at, id
    """
)


def assign_reports(
    session: Session, service_id: int, area_id: int | None, now: datetime
) -> list[Incident]:
    """Put every unassigned report for this service and suburb into an incident.

    Returns the incidents that received reports. The caller commits.
    """
    rows = session.execute(
        CLUSTER_SQL,
        {
            "service_id": service_id,
            "area_id": area_id,
            "since": now - LOOKBACK,
            "gap_seconds": CLUSTER_GAP.total_seconds(),
            "radius": CLUSTER_RADIUS,
        },
    ).all()

    clusters: dict[tuple[int, int], list] = {}
    for row in rows:
        clusters.setdefault((row.session_no, row.cluster_no), []).append(row)

    service = session.get(Service, service_id)
    touched: list[Incident] = []
    for members in clusters.values():
        waiting = [m for m in members if m.incident_id is None]
        if not waiting:
            continue
        open_ids = []
        for member in members:
            if member.incident_id is not None:
                incident = session.get(Incident, member.incident_id)
                if incident.stage != int(Stage.RESTORED):
                    open_ids.append(incident.id)
        if open_ids:
            target = session.get(Incident, min(open_ids))
        else:
            target = Incident(
                service_id=service_id,
                area_id=area_id,
                title=f"{service.name}: reported problem",
                started_at=min(m.created_at for m in members),
            )
            session.add(target)
            session.flush()
        for member in waiting:
            session.get(Report, member.id).incident_id = target.id
        touched.append(target)
    session.flush()
    return touched

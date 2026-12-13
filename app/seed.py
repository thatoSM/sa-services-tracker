"""Put a few made-up incidents in the database so the website has something to show.

Run it with: python -m app.seed
"""

from sqlalchemy import select

from app.db import SessionLocal
from app.geo import point
from app.incidents import advance_stage
from app.models import Area, Incident, Service, User, utc_now
from app.stages import Stage


def seed() -> None:
    with SessionLocal() as session:
        if session.scalar(select(Service.id).limit(1)):
            print("The database already has services, so nothing was added.")
            return

        for name in ("demo-1", "demo-2"):
            session.add(User(id=name, email=f"{name}@example.invalid", verified_at=utc_now()))

        sandton = Area(
            name="Sandton", location=point(-26.1076, 28.0567), municipality="City of Johannesburg"
        )
        cape_town = Area(
            name="Cape Town CBD",
            location=point(-33.9249, 18.4241),
            municipality="City of Cape Town",
        )
        grid = Service(name="Sandton power", category="electricity", source="crowd", area=sandton)
        water = Service(name="Cape Town water", category="water", source="crowd", area=cape_town)
        session.add_all([grid, water])
        session.flush()

        power_cut = Incident(
            service_id=grid.id, area_id=sandton.id, title="Power out on Rivonia Road"
        )
        no_water = Incident(service_id=water.id, area_id=cape_town.id, title="No water in the CBD")
        fixed = Incident(
            service_id=water.id, area_id=cape_town.id, title="Burst pipe on Long Street"
        )
        session.add_all([power_cut, no_water, fixed])
        session.commit()

        advance_stage(session, power_cut.id, "demo-1", Stage.LOGGED, "Whole street is dark")
        advance_stage(session, power_cut.id, "demo-2", Stage.TECHNICIANS_FIXING, "Crew has arrived")
        advance_stage(session, fixed.id, "demo-1", Stage.RESTORED, "Water is back")
        print("Added 2 areas, 2 services and 3 incidents.")


if __name__ == "__main__":
    seed()

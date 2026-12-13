"""Small admin commands. Run: python -m app.admin set-role someone@example.com municipality"""

import sys

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Area, Service, User

ROLES = ("resident", "municipality", "system")


def set_role(email: str, role: str) -> None:
    if role not in ROLES:
        raise SystemExit(f"Role must be one of: {', '.join(ROLES)}")
    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            raise SystemExit("No account with that email. Ask them to sign in once first.")
        user.role = role
        session.commit()
        print(f"{user.email} is now {role}.")


def add_statuspage(name: str, url: str, category: str) -> None:
    if not url.startswith("https://"):
        raise SystemExit("The status page address must start with https://")
    with SessionLocal() as session:
        session.add(Service(name=name, category=category, source="statuspage", source_ref=url))
        session.commit()
        print(f"Added {name}. The poller will check {url} when it is switched on.")


def set_municipality(area_name: str, municipality: str) -> None:
    with SessionLocal() as session:
        area = session.scalar(select(Area).where(Area.name == area_name))
        if area is None:
            raise SystemExit("No area with that exact name.")
        area.municipality = municipality
        session.commit()
        print(f"{area.name} now belongs to {municipality}.")


USAGE = (
    "Usage:\n"
    "  python -m app.admin set-role EMAIL ROLE\n"
    "  python -m app.admin add-statuspage NAME HTTPS_URL CATEGORY\n"
    "  python -m app.admin set-municipality AREA_NAME MUNICIPALITY"
)

if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 3 and args[0] == "set-role":
        set_role(args[1], args[2])
    elif len(args) == 4 and args[0] == "add-statuspage":
        add_statuspage(args[1], args[2], args[3])
    elif len(args) == 3 and args[0] == "set-municipality":
        set_municipality(args[1], args[2])
    else:
        raise SystemExit(USAGE)

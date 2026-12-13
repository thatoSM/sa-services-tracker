"""Small admin commands. Run: python -m app.admin set-role someone@example.com municipality"""

import sys

from sqlalchemy import select

from app.db import SessionLocal
from app.models import User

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


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] != "set-role":
        raise SystemExit("Usage: python -m app.admin set-role EMAIL ROLE")
    set_role(sys.argv[2], sys.argv[3])

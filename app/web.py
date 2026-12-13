"""Shared pieces for the web routes: the database session and the templates."""

from collections.abc import Iterator
from pathlib import Path

from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.db import SessionLocal

BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def get_db() -> Iterator[Session]:
    """Give each request its own database session and close it afterwards."""
    with SessionLocal() as session:
        yield session

from datetime import datetime, timezone

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utc_now() -> datetime:
    """Current time in UTC, used as a default timestamp."""
    return datetime.now(timezone.utc)


class Service(Base):
    """Something we track: an Eskom area, a website, a water supply."""

    __tablename__ = "services"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    category: Mapped[str] = mapped_column(String(30))  # electricity, online, water, network, municipal
    source: Mapped[str] = mapped_column(String(30))  # esp, statuspage, crowd
    source_ref: Mapped[str | None] = mapped_column(String(200))  # ESP area id or status page URL

    incidents: Mapped[list["Incident"]] = relationship(back_populates="service")
    reports: Mapped[list["Report"]] = relationship(back_populates="service")


class Incident(Base):
    """An outage. Open while ended_at is empty."""

    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"))
    title: Mapped[str] = mapped_column(String(200))
    started_at: Mapped[datetime] = mapped_column(default=utc_now)
    ended_at: Mapped[datetime | None] = mapped_column(default=None)

    service: Mapped["Service"] = relationship(back_populates="incidents")


class Report(Base):
    """A user-submitted outage report."""

    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"))
    description: Mapped[str] = mapped_column(String(500))
    latitude: Mapped[float]
    longitude: Mapped[float]
    reporter_hash: Mapped[str] = mapped_column(String(64))  # hashed IP, for spam limits
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

    service: Mapped["Service"] = relationship(back_populates="reports")
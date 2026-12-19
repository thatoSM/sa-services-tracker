from datetime import UTC, datetime

from geoalchemy2 import Geometry
from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.stages import Stage


def utc_now() -> datetime:
    """Current time in UTC, used as a default timestamp."""
    return datetime.now(UTC)


class Area(Base):
    """A place we group services by, such as a suburb or a municipality."""

    __tablename__ = "areas"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    location = mapped_column(Geometry("POINT", srid=4326), nullable=True)  # centre of the area
    esp_area_id: Mapped[str | None] = mapped_column(String(100))  # id from the ESP API
    municipality: Mapped[str | None] = mapped_column(String(100))  # who is responsible for it

    services: Mapped[list["Service"]] = relationship(back_populates="area")


class Service(Base):
    """Something we track: an Eskom area, a website, a water supply."""

    __tablename__ = "services"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    category: Mapped[str] = mapped_column(String(30))  # electricity, online, water, network, municipal
    source: Mapped[str] = mapped_column(String(30))  # esp, statuspage, crowd
    source_ref: Mapped[str | None] = mapped_column(String(200))  # ESP area id or status page URL
    area_id: Mapped[int | None] = mapped_column(ForeignKey("areas.id"))

    area: Mapped["Area | None"] = relationship(back_populates="services")
    incidents: Mapped[list["Incident"]] = relationship(back_populates="service")
    reports: Mapped[list["Report"]] = relationship(back_populates="service")


class Incident(Base):
    """An outage. Open while ended_at is empty."""

    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"))
    title: Mapped[str] = mapped_column(String(200))
    area_id: Mapped[int | None] = mapped_column(ForeignKey("areas.id"))  # the suburb it is in
    stage: Mapped[int] = mapped_column(default=int(Stage.REPORTED))
    started_at: Mapped[datetime] = mapped_column(default=utc_now)
    ended_at: Mapped[datetime | None] = mapped_column(default=None)

    service: Mapped["Service"] = relationship(back_populates="incidents")
    updates: Mapped[list["IncidentUpdate"]] = relationship(back_populates="incident")


class IncidentUpdate(Base):
    """One account moving an incident to a new stage. One row per account per incident."""

    __tablename__ = "incident_updates"
    __table_args__ = (UniqueConstraint("incident_id", "user_id", name="uq_incident_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id"))
    user_id: Mapped[str] = mapped_column(String(64))
    from_stage: Mapped[int]
    to_stage: Mapped[int]
    note: Mapped[str | None] = mapped_column(String(500))
    # The utility's own number for this fault, if the person has one. Neighbours can quote it.
    utility_reference_number: Mapped[str | None] = mapped_column(String(64))
    # How the person knows: see app/incidents.py SOURCES.
    source: Mapped[str] = mapped_column(String(30), default="own_observation")
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

    incident: Mapped["Incident"] = relationship(back_populates="updates")


class Report(Base):
    """A user-submitted outage report."""

    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"))
    description: Mapped[str] = mapped_column(String(500))
    location = mapped_column(Geometry("POINT", srid=4326), nullable=False)  # where the outage was reported
    reporter_hash: Mapped[str] = mapped_column(String(64))  # hashed IP, for spam limits
    user_id: Mapped[str | None] = mapped_column(String(32), ForeignKey("users.id"))
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id"))
    area_id: Mapped[int | None] = mapped_column(ForeignKey("areas.id"))  # nearest area, or the service's
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    # A random id the phone makes once per report. If the phone sends the same report twice
    # (a bad signal, a retry from the offline queue), the second send finds this row.
    client_id: Mapped[str | None] = mapped_column(String(64))

    service: Mapped["Service"] = relationship(back_populates="reports")

    __table_args__ = (UniqueConstraint("user_id", "client_id", name="uq_report_user_client"),)


class User(Base):
    """An account. It counts as verified once the owner has used a sign-in link we emailed."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    role: Mapped[str] = mapped_column(String(20), default="resident")  # resident, municipality, system
    verified_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class MagicLink(Base):
    """A one-time sign-in link. Only a hash of the secret is stored."""

    __tablename__ = "magic_links"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    ip_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None] = mapped_column(default=None)


class PushSubscription(Base):
    """One browser that asked for alerts about one suburb. No account is needed to subscribe."""

    __tablename__ = "push_subscriptions"
    __table_args__ = (UniqueConstraint("endpoint", "area_id", name="uq_push_endpoint_area"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(1000))  # the browser's private push address
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.id"), index=True)
    ip_hash: Mapped[str] = mapped_column(String(64))  # hashed IP, for spam limits
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

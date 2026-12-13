"""Add PostGIS locations to areas and reports

Revision ID: 0002
Revises: 0001
"""

import geoalchemy2
import sqlalchemy as sa

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    # Areas: a centre point replaces the two plain number columns.
    op.add_column(
        "areas",
        sa.Column(
            "location", geoalchemy2.Geometry("POINT", srid=4326, spatial_index=False), nullable=True
        ),
    )
    op.execute(
        "UPDATE areas SET location = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326) "
        "WHERE latitude IS NOT NULL AND longitude IS NOT NULL"
    )
    op.drop_column("areas", "latitude")
    op.drop_column("areas", "longitude")

    # Reports: add as optional, copy the old numbers across, then make it required.
    op.add_column(
        "reports",
        sa.Column(
            "location", geoalchemy2.Geometry("POINT", srid=4326, spatial_index=False), nullable=True
        ),
    )
    op.execute("UPDATE reports SET location = ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)")
    op.alter_column("reports", "location", nullable=False)
    op.drop_column("reports", "latitude")
    op.drop_column("reports", "longitude")

    # GiST indexes make "what is near here" queries fast.
    op.create_index("idx_areas_location", "areas", ["location"], postgresql_using="gist")
    op.create_index("idx_reports_location", "reports", ["location"], postgresql_using="gist")


def downgrade() -> None:
    op.drop_index("idx_reports_location", table_name="reports")
    op.drop_index("idx_areas_location", table_name="areas")

    op.add_column("reports", sa.Column("latitude", sa.Double(), nullable=True))
    op.add_column("reports", sa.Column("longitude", sa.Double(), nullable=True))
    op.execute("UPDATE reports SET latitude = ST_Y(location), longitude = ST_X(location)")
    op.alter_column("reports", "latitude", nullable=False)
    op.alter_column("reports", "longitude", nullable=False)
    op.drop_column("reports", "location")

    op.add_column("areas", sa.Column("latitude", sa.Double(), nullable=True))
    op.add_column("areas", sa.Column("longitude", sa.Double(), nullable=True))
    op.execute(
        "UPDATE areas SET latitude = ST_Y(location), longitude = ST_X(location) "
        "WHERE location IS NOT NULL"
    )
    op.drop_column("areas", "location")

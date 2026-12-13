"""Incidents and reports belong to an area (suburb)

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("incidents", sa.Column("area_id", sa.Integer(), nullable=True))
    op.add_column("reports", sa.Column("area_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_incidents_area_id", "incidents", "areas", ["area_id"], ["id"])
    op.create_foreign_key("fk_reports_area_id", "reports", "areas", ["area_id"], ["id"])
    # Old rows take the suburb of their service.
    op.execute(
        "UPDATE incidents SET area_id = services.area_id "
        "FROM services WHERE incidents.service_id = services.id"
    )
    op.execute(
        "UPDATE reports SET area_id = services.area_id "
        "FROM services WHERE reports.service_id = services.id"
    )


def downgrade() -> None:
    op.drop_constraint("fk_reports_area_id", "reports", type_="foreignkey")
    op.drop_constraint("fk_incidents_area_id", "incidents", type_="foreignkey")
    op.drop_column("reports", "area_id")
    op.drop_column("incidents", "area_id")

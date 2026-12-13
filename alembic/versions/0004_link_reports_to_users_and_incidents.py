"""Link reports to users and incidents

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reports", sa.Column("user_id", sa.String(length=32), nullable=True))
    op.add_column("reports", sa.Column("incident_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_reports_user_id", "reports", "users", ["user_id"], ["id"])
    op.create_foreign_key("fk_reports_incident_id", "reports", "incidents", ["incident_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_reports_incident_id", "reports", type_="foreignkey")
    op.drop_constraint("fk_reports_user_id", "reports", type_="foreignkey")
    op.drop_column("reports", "incident_id")
    op.drop_column("reports", "user_id")

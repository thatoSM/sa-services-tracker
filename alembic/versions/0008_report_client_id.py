"""Reports carry a client id so a resent report is saved only once

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reports", sa.Column("client_id", sa.String(64), nullable=True))
    op.create_unique_constraint("uq_report_user_client", "reports", ["user_id", "client_id"])


def downgrade() -> None:
    op.drop_constraint("uq_report_user_client", "reports", type_="unique")
    op.drop_column("reports", "client_id")

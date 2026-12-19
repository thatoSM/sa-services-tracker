"""Web push subscriptions, one row per browser per suburb

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("endpoint", sa.String(1000), nullable=False),
        sa.Column("p256dh", sa.String(200), nullable=False),
        sa.Column("auth", sa.String(100), nullable=False),
        sa.Column("area_id", sa.Integer(), sa.ForeignKey("areas.id"), nullable=False),
        sa.Column("ip_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("endpoint", "area_id", name="uq_push_endpoint_area"),
    )
    op.create_index("ix_push_subscriptions_area_id", "push_subscriptions", ["area_id"])


def downgrade() -> None:
    op.drop_index("ix_push_subscriptions_area_id", table_name="push_subscriptions")
    op.drop_table("push_subscriptions")

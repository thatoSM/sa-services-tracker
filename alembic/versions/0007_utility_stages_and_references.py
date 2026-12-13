"""New stage names, utility reference number and source on updates

The stages used to be reported, confirmed, fixing, resolved (1 to 4). They are now
reported, logged, fault_finding, technicians_fixing, restored (1 to 5).

    old confirmed (2) -> logged (2)
    old fixing (3)    -> technicians_fixing (4)
    old resolved (4)  -> restored (5)
    fault_finding (3) is new and has no old rows

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def _remap(order: list[tuple[int, int]]) -> None:
    """Change stage numbers in every table that stores one. Order matters: do the highest first."""
    for old, new in order:
        op.execute(f"UPDATE incidents SET stage = {new} WHERE stage = {old}")
        op.execute(f"UPDATE incident_updates SET from_stage = {new} WHERE from_stage = {old}")
        op.execute(f"UPDATE incident_updates SET to_stage = {new} WHERE to_stage = {old}")


def upgrade() -> None:
    op.add_column(
        "incident_updates",
        sa.Column("utility_reference_number", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "incident_updates",
        sa.Column("source", sa.String(length=30), nullable=False, server_default="own_observation"),
    )
    op.alter_column("incident_updates", "source", server_default=None)
    _remap([(4, 5), (3, 4)])
    op.execute(
        "UPDATE incident_updates SET source = 'statuspage' WHERE user_id LIKE 'system-statuspage-%'"
    )


def downgrade() -> None:
    # fault_finding (3) has no old name, so it becomes confirmed (2). That loses detail.
    _remap([(3, 2), (4, 3), (5, 4)])
    op.drop_column("incident_updates", "source")
    op.drop_column("incident_updates", "utility_reference_number")

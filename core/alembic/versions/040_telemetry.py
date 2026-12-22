"""add installation telemetry

Revision ID: 040_telemetry
Revises: 039_plan_action
Create Date: 2026-12-22

``setup_state.installation_id`` is this installation's own random id, made
only if it reports; ``telemetry_installation`` is what the counting server
keeps, one row per reporting installation (docs/telemetry.md).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "040_telemetry"
down_revision = "039_plan_action"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("setup_state", sa.Column("installation_id", sa.String(length=36)))
    op.create_table(
        "telemetry_installation",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("schema_revision", sa.String(length=64), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("telemetry_installation")
    op.drop_column("setup_state", "installation_id")

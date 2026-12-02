"""add model duplicate-check fields to incident_similarities

Revision ID: 0006_add_duplicate_check
Revises: 0005_create_incident_events
Create Date: 2026-12-01

Stores which model decided a suggestion and its stated reason, so the person
confirming it can see why it was suggested.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006_add_duplicate_check"
down_revision: str | None = "0005_create_incident_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "incident_similarities",
        sa.Column("ai_model", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "incident_similarities",
        sa.Column("ai_reason", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("incident_similarities", "ai_reason")
    op.drop_column("incident_similarities", "ai_model")

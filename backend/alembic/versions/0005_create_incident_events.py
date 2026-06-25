"""create incident_events table

Revision ID: 0005_create_incident_events
Revises: 0004_create_triage_results
Create Date: 2026-06-03

Phase 3B: record an incident timeline of important actions.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005_create_incident_events"
down_revision: str | None = "0004_create_triage_results"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_EVENT_TYPE = sa.Enum(
    "incident_created",
    "embedding_generated",
    "duplicate_suggested",
    "marked_duplicate",
    "marked_related",
    "relationship_rejected",
    "triage_generated",
    "status_changed",
    name="event_type",
    native_enum=False,
)


def upgrade() -> None:
    op.create_table(
        "incident_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "incident_id",
            sa.Integer(),
            sa.ForeignKey("incidents.id"),
            nullable=False,
        ),
        sa.Column("event_type", _EVENT_TYPE, nullable=False),
        sa.Column("event_message", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_incident_events_incident_id",
        "incident_events",
        ["incident_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_incident_events_incident_id", table_name="incident_events"
    )
    op.drop_table("incident_events")

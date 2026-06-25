"""create incidents table

Revision ID: 0001_create_incidents
Revises:
Create Date: 2026-06-02

Phase 1: incidents table only. No embedding/vector column yet.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001_create_incidents"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_STATUS = sa.Enum(
    "open",
    "investigating",
    "resolved",
    "closed",
    name="incident_status",
    native_enum=False,
)
_SEVERITY = sa.Enum(
    "low",
    "medium",
    "high",
    "critical",
    name="incident_severity",
    native_enum=False,
)
_ENVIRONMENT = sa.Enum(
    "production",
    "staging",
    "local",
    "development",
    "other",
    name="incident_environment",
    native_enum=False,
)


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("service_name", sa.String(length=255), nullable=False),
        sa.Column("environment", _ENVIRONMENT, nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("logs", sa.Text(), nullable=True),
        sa.Column("stack_trace", sa.Text(), nullable=True),
        sa.Column("status", _STATUS, nullable=False),
        sa.Column("severity", _SEVERITY, nullable=False),
        sa.Column("reporter", sa.String(length=255), nullable=True),
        sa.Column("combined_text", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("incidents")

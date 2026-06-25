"""create triage_results table

Revision ID: 0004_create_triage_results
Revises: 0003_incident_similarities
Create Date: 2026-06-03

Phase 3A: persist AI-generated triage results for incidents.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004_create_triage_results"
down_revision: str | None = "0003_incident_similarities"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "triage_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "incident_id",
            sa.Integer(),
            sa.ForeignKey("incidents.id"),
            nullable=False,
        ),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("likely_root_cause", sa.Text(), nullable=False),
        sa.Column("suggested_severity", sa.String(length=20), nullable=False),
        sa.Column("suggested_owner", sa.String(length=20), nullable=False),
        sa.Column("debugging_checklist", sa.JSON(), nullable=False),
        sa.Column("model_name", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_triage_results_incident_id",
        "triage_results",
        ["incident_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_triage_results_incident_id", table_name="triage_results"
    )
    op.drop_table("triage_results")

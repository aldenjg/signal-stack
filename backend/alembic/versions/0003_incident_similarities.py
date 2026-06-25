"""create incident_similarities table

Revision ID: 0003_incident_similarities
Revises: 0002_add_embedding
Create Date: 2026-06-02

Phase 2E-2: persist suggested/confirmed duplicate & related relationships.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_incident_similarities"
down_revision: str | None = "0002_add_embedding"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_RELATIONSHIP_TYPE = sa.Enum(
    "suggested_duplicate",
    "suggested_related",
    "confirmed_duplicate",
    "related",
    "rejected",
    name="relationship_type",
    native_enum=False,
)


def upgrade() -> None:
    op.create_table(
        "incident_similarities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "source_incident_id",
            sa.Integer(),
            sa.ForeignKey("incidents.id"),
            nullable=False,
        ),
        sa.Column(
            "matched_incident_id",
            sa.Integer(),
            sa.ForeignKey("incidents.id"),
            nullable=False,
        ),
        sa.Column("similarity_score", sa.Float(), nullable=False),
        sa.Column("relationship_type", _RELATIONSHIP_TYPE, nullable=False),
        sa.Column(
            "confirmed_by_user",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_incident_similarities_source_incident_id",
        "incident_similarities",
        ["source_incident_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_incident_similarities_source_incident_id",
        table_name="incident_similarities",
    )
    op.drop_table("incident_similarities")

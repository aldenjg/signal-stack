"""enable pgvector and add embedding column to incidents

Revision ID: 0002_add_embedding
Revises: 0001_create_incidents
Create Date: 2026-06-02

Phase 2B: prepare for embedding-based duplicate detection. Enables the pgvector
extension and adds a nullable embedding column. No embeddings are generated yet.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

from app.models.incident import EMBEDDING_DIMENSION

# revision identifiers, used by Alembic.
revision: str = "0002_add_embedding"
down_revision: str | None = "0001_create_incidents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column(
        "incidents",
        sa.Column("embedding", Vector(EMBEDDING_DIMENSION), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("incidents", "embedding")
    # Intentionally leave the vector extension in place; other objects may use it.

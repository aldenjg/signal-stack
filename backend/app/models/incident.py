"""Incident SQLAlchemy model and its domain enums.

Embeddings / pgvector columns are intentionally not added yet (Phase 2).
"""

import enum
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Enum, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

# Dimension of the embedding vectors stored for duplicate detection. Matches
# OpenAI's text-embedding-3-small output size. Defined once and referenced
# everywhere so the dimension is never hardcoded as a magic number.
EMBEDDING_DIMENSION = 1536


class IncidentStatus(str, enum.Enum):
    """Lifecycle status of an incident."""

    open = "open"
    investigating = "investigating"
    resolved = "resolved"
    closed = "closed"


class IncidentSeverity(str, enum.Enum):
    """Severity of an incident."""

    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class IncidentEnvironment(str, enum.Enum):
    """Environment the incident was observed in."""

    production = "production"
    staging = "staging"
    local = "local"
    development = "development"
    other = "other"


# native_enum=False renders these as VARCHAR + CHECK constraint, which is
# portable across Postgres and SQLite (used in tests) and avoids managing a
# native Postgres ENUM type in migrations.
def _enum_column(enum_cls: type[enum.Enum]) -> Enum:
    return Enum(enum_cls, native_enum=False, validate_strings=True)


class Incident(Base):
    """A reported production incident."""

    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    service_name: Mapped[str] = mapped_column(String(255), nullable=False)
    environment: Mapped[IncidentEnvironment] = mapped_column(
        _enum_column(IncidentEnvironment), nullable=False
    )

    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    logs: Mapped[str | None] = mapped_column(Text, nullable=True)
    stack_trace: Mapped[str | None] = mapped_column(Text, nullable=True)

    status: Mapped[IncidentStatus] = mapped_column(
        _enum_column(IncidentStatus),
        nullable=False,
        default=IncidentStatus.open,
    )
    severity: Mapped[IncidentSeverity] = mapped_column(
        _enum_column(IncidentSeverity),
        nullable=False,
        default=IncidentSeverity.medium,
    )

    reporter: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Searchable text blob built from the incident fields. Used later for
    # embeddings; for now it is just stored.
    combined_text: Mapped[str] = mapped_column(Text, nullable=False)

    # Embedding vector of combined_text, populated later for duplicate
    # detection. Nullable because existing/new incidents may not be embedded
    # yet (no embeddings are generated in this phase).
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(EMBEDDING_DIMENSION), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

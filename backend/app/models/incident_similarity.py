"""IncidentSimilarity model: persisted duplicate/related suggestions.

Records the human-in-the-loop relationship between a source incident and a
matched incident. Suggestions start unconfirmed; a user later confirms/rejects.
"""

import enum
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class RelationshipType(str, enum.Enum):
    """Type of relationship between two incidents."""

    suggested_duplicate = "suggested_duplicate"
    suggested_related = "suggested_related"
    confirmed_duplicate = "confirmed_duplicate"
    related = "related"
    rejected = "rejected"


class IncidentSimilarity(Base):
    """A suggested or confirmed relationship between two incidents."""

    __tablename__ = "incident_similarities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    source_incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id"), nullable=False, index=True
    )
    matched_incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id"), nullable=False
    )

    similarity_score: Mapped[float] = mapped_column(Float, nullable=False)

    relationship_type: Mapped[RelationshipType] = mapped_column(
        # native_enum=False renders as VARCHAR + CHECK (portable to SQLite).
        Enum(RelationshipType, native_enum=False, validate_strings=True),
        nullable=False,
    )

    confirmed_by_user: Mapped[bool] = mapped_column(
        nullable=False, default=False
    )

    # Set when the model duplicate check decided this suggestion; null when it
    # was suggested on similarity score alone (e.g. the check failed).
    ai_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    ai_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

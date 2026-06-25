"""IncidentEvent model: a timeline of important actions on an incident."""

import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class EventType(str, enum.Enum):
    """Types of events recorded on an incident timeline."""

    incident_created = "incident_created"
    embedding_generated = "embedding_generated"
    duplicate_suggested = "duplicate_suggested"
    marked_duplicate = "marked_duplicate"
    marked_related = "marked_related"
    relationship_rejected = "relationship_rejected"
    triage_generated = "triage_generated"
    status_changed = "status_changed"


class IncidentEvent(Base):
    """A single timeline event for an incident."""

    __tablename__ = "incident_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id"), nullable=False, index=True
    )

    event_type: Mapped[EventType] = mapped_column(
        # native_enum=False renders as VARCHAR + CHECK (portable to SQLite).
        Enum(EventType, native_enum=False, validate_strings=True),
        nullable=False,
    )
    event_message: Mapped[str] = mapped_column(
        Text, nullable=False, default=""
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

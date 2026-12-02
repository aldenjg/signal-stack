"""Pydantic schemas for incident relationships (similarities)."""

import enum
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.incident_similarity import RelationshipType


class RelationshipUpdateType(str, enum.Enum):
    """Relationship types a user may set via PATCH (human confirmation)."""

    confirmed_duplicate = "confirmed_duplicate"
    related = "related"
    rejected = "rejected"


class RelationshipRead(BaseModel):
    """A persisted incident relationship."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    source_incident_id: int
    matched_incident_id: int
    similarity_score: float
    relationship_type: RelationshipType
    confirmed_by_user: bool
    # Model that decided the suggestion and why; null if suggested on score alone.
    ai_model: str | None = None
    ai_reason: str | None = None
    created_at: datetime


class RelationshipUpdate(BaseModel):
    """Request body for confirming/rejecting a suggested relationship."""

    relationship_type: RelationshipUpdateType
    confirmed_by_user: bool = True

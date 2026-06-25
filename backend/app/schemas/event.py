"""Pydantic schemas for incident timeline events."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.incident_event import EventType


class IncidentEventRead(BaseModel):
    """A single incident timeline event."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    incident_id: int
    event_type: EventType
    event_message: str
    created_at: datetime

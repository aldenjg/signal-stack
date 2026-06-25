"""Pydantic schemas for incidents.

Reuses the domain enums defined on the model so validation values stay in one
place.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.incident import (
    IncidentEnvironment,
    IncidentSeverity,
    IncidentStatus,
)


class IncidentCreate(BaseModel):
    """Request body for creating an incident."""

    title: str = Field(min_length=1, max_length=255)
    service_name: str = Field(min_length=1, max_length=255)
    environment: IncidentEnvironment
    description: str | None = None
    logs: str | None = None
    stack_trace: str | None = None
    reporter: str | None = Field(default=None, max_length=255)
    status: IncidentStatus = IncidentStatus.open
    severity: IncidentSeverity = IncidentSeverity.medium


class IncidentUpdate(BaseModel):
    """Request body for partially updating an incident. All fields optional."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    service_name: str | None = Field(default=None, min_length=1, max_length=255)
    environment: IncidentEnvironment | None = None
    description: str | None = None
    logs: str | None = None
    stack_trace: str | None = None
    reporter: str | None = Field(default=None, max_length=255)
    status: IncidentStatus | None = None
    severity: IncidentSeverity | None = None


class IncidentRead(BaseModel):
    """Full incident representation returned by detail endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    service_name: str
    environment: IncidentEnvironment
    description: str | None
    logs: str | None
    stack_trace: str | None
    status: IncidentStatus
    severity: IncidentSeverity
    reporter: str | None
    combined_text: str
    created_at: datetime
    updated_at: datetime


class IncidentListItem(BaseModel):
    """Lightweight incident representation for list endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    service_name: str
    environment: IncidentEnvironment
    status: IncidentStatus
    severity: IncidentSeverity
    created_at: datetime


class SimilarIncidentRead(BaseModel):
    """A nearest-neighbor match for a source incident. No embedding exposed."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    service_name: str
    status: IncidentStatus
    severity: IncidentSeverity
    similarity_score: float
    classification: str

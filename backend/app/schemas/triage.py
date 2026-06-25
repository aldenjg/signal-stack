"""Pydantic schemas for AI triage results."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class TriageResultRead(BaseModel):
    """A persisted AI triage result."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    incident_id: int
    summary: str
    likely_root_cause: str
    suggested_severity: str
    suggested_owner: str
    debugging_checklist: list[str]
    model_name: str
    created_at: datetime

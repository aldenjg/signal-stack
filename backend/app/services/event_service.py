"""Incident timeline events.

Small helper service used by the other workflows to record important actions.
"""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.incident_event import EventType, IncidentEvent


def create_event(
    db: Session,
    incident_id: int,
    event_type: EventType,
    event_message: str = "",
) -> IncidentEvent:
    """Record a timeline event for an incident."""
    event = IncidentEvent(
        incident_id=incident_id,
        event_type=EventType(event_type),
        event_message=event_message,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def get_events_for_incident(
    db: Session, incident_id: int
) -> Sequence[IncidentEvent]:
    """Return an incident's events ordered oldest to newest."""
    stmt = (
        select(IncidentEvent)
        .where(IncidentEvent.incident_id == incident_id)
        .order_by(IncidentEvent.created_at.asc(), IncidentEvent.id.asc())
    )
    return list(db.scalars(stmt).all())

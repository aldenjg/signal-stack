"""Triage orchestration.

Loads an incident (and its similar incidents, when embedded), asks the AI
service for a structured triage summary, and persists it. Reads return the
latest stored result.
"""

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.incident import Incident
from app.models.incident_event import EventType
from app.models.triage_result import TriageResult
from app.services import event_service, similarity_service
from app.services.ai_service import AIService

# How many similar incidents to feed into the triage prompt.
TRIAGE_SIMILAR_LIMIT = 5


class IncidentNotFoundError(ValueError):
    """Raised when the incident to triage does not exist."""


def generate_and_store_triage_result(
    db: Session,
    incident_id: int,
    ai_service: AIService,
    find_similar: Callable | None = None,
) -> TriageResult:
    """Generate a triage result for an incident and persist it.

    Loads the incident (404 -> IncidentNotFoundError), gathers similar
    incidents when the incident has an embedding, calls the AI service, stores
    the result, and returns it.
    """
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise IncidentNotFoundError(f"Incident {incident_id} not found.")

    finder = find_similar or similarity_service.find_similar_incidents
    similar = None
    if incident.embedding is not None:
        similar = finder(db, incident_id, limit=TRIAGE_SIMILAR_LIMIT)

    triage = ai_service.generate_triage_summary(incident, similar)

    result = TriageResult(
        incident_id=incident.id,
        summary=triage["summary"],
        likely_root_cause=triage["likely_root_cause"],
        suggested_severity=triage["suggested_severity"],
        suggested_owner=triage["suggested_owner"],
        debugging_checklist=triage["debugging_checklist"],
        model_name=ai_service.triage_model,
    )
    db.add(result)
    db.commit()
    db.refresh(result)

    event_service.create_event(
        db,
        incident.id,
        EventType.triage_generated,
        f"Triage generated ({result.model_name}).",
    )
    return result


def get_latest_triage_result(
    db: Session, incident_id: int
) -> TriageResult | None:
    """Return the most recent triage result for an incident, or None."""
    stmt = (
        select(TriageResult)
        .where(TriageResult.incident_id == incident_id)
        .order_by(TriageResult.created_at.desc(), TriageResult.id.desc())
        .limit(1)
    )
    return db.scalars(stmt).first()

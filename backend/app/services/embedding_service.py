"""Embedding orchestration for incidents.

Bridges the incident records and the AI provider boundary. This is not wired
into incident creation yet — it is invoked explicitly for now.
"""

from sqlalchemy.orm import Session

from app.models.incident import Incident
from app.services.ai_service import AIService


def generate_and_store_incident_embedding(
    db: Session,
    incident_id: int,
    ai_service: AIService | None = None,
) -> Incident:
    """Embed an incident's combined_text and persist it.

    Loads the incident, generates an embedding from its combined_text via the
    AI service, stores it on the incident, commits, and returns the updated
    incident. Raises ValueError if the incident does not exist.
    """
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise ValueError(f"Incident {incident_id} not found.")

    service = ai_service or AIService()
    incident.embedding = service.generate_embedding(incident.combined_text)

    db.commit()
    db.refresh(incident)
    return incident

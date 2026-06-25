"""Business logic for incidents.

Route handlers stay thin and delegate here. AI/embeddings/similarity are not
involved yet (later phases).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.incident import Incident
from app.models.incident_event import EventType
from app.schemas.incident import IncidentCreate, IncidentUpdate
from app.services import event_service
from app.services.ai_service import AIService

# Weighted spec for the combined text blob: (label, attribute, repeat count),
# in output order. High-signal fields are repeated so that, once this text is
# embedded for duplicate detection (a later phase), they carry more weight.
# Order and weights are fixed so the output is deterministic for a given input.
_COMBINED_TEXT_SPEC: tuple[tuple[str, str, int], ...] = (
    ("Title", "title", 3),
    ("Service", "service_name", 2),
    ("Environment", "environment", 1),
    ("Severity", "severity", 1),
    ("Description", "description", 1),
    ("Logs", "logs", 3),
    ("Stack Trace", "stack_trace", 2),
)

# Attributes that, when changed, require regenerating combined_text.
_COMBINED_TEXT_ATTRS: frozenset[str] = frozenset(
    attr for _, attr, _ in _COMBINED_TEXT_SPEC
)


def build_combined_text(incident: Incident) -> str:
    """Build a weighted, labeled text blob from the incident fields.

    High-signal fields are repeated (title x3, service x2, logs x3,
    stack_trace x2) to emphasize them for future embedding-based duplicate
    detection. Blank or missing optional fields are omitted entirely. The
    output is deterministic for a given incident.
    """
    lines: list[str] = []
    for label, attr, repeat in _COMBINED_TEXT_SPEC:
        value = getattr(incident, attr)
        if value is None:
            continue
        # Enums (e.g. environment, severity) serialize via their string value.
        text = value.value if hasattr(value, "value") else str(value)
        text = text.strip()
        if not text:
            continue
        line = f"{label}: {text}"
        lines.extend([line] * repeat)
    return "\n".join(lines)


def _build_incident(data: IncidentCreate) -> Incident:
    """Construct an unpersisted Incident with combined_text populated."""
    incident = Incident(
        title=data.title,
        service_name=data.service_name,
        environment=data.environment,
        description=data.description,
        logs=data.logs,
        stack_trace=data.stack_trace,
        status=data.status,
        severity=data.severity,
        reporter=data.reporter,
        combined_text="",
    )
    incident.combined_text = build_combined_text(incident)
    return incident


def create_incident(db: Session, data: IncidentCreate) -> Incident:
    """Create and persist a new incident, generating combined_text.

    Does not generate an embedding; embedding stays null. Used internally and
    in tests. The API creation path uses create_incident_with_embedding.
    """
    incident = _build_incident(data)
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident


def create_incident_with_embedding(
    db: Session, data: IncidentCreate, ai_service: AIService
) -> Incident:
    """Create an incident and store its embedding atomically.

    The embedding is generated before commit, so if embedding generation
    fails, nothing is persisted (no embedding-less incident is left behind).
    """
    incident = _build_incident(data)
    incident.embedding = ai_service.generate_embedding(incident.combined_text)

    db.add(incident)
    db.commit()
    db.refresh(incident)

    event_service.create_event(
        db,
        incident.id,
        EventType.incident_created,
        f"Incident created: {incident.title}",
    )
    event_service.create_event(
        db,
        incident.id,
        EventType.embedding_generated,
        "Embedding generated and stored.",
    )
    return incident


def list_incidents(db: Session) -> list[Incident]:
    """Return all incidents, newest first."""
    stmt = select(Incident).order_by(Incident.created_at.desc(), Incident.id.desc())
    return list(db.scalars(stmt).all())


def get_incident(db: Session, incident_id: int) -> Incident | None:
    """Return a single incident by id, or None if not found."""
    return db.get(Incident, incident_id)


def update_incident(
    db: Session, incident: Incident, data: IncidentUpdate
) -> Incident:
    """Apply a partial update and regenerate combined_text if needed."""
    changes = data.model_dump(exclude_unset=True)
    old_status = incident.status
    for field, value in changes.items():
        setattr(incident, field, value)

    # Regenerate the blob only when a contributing field changed.
    if _COMBINED_TEXT_ATTRS & changes.keys():
        incident.combined_text = build_combined_text(incident)

    db.commit()
    db.refresh(incident)

    if "status" in changes and incident.status != old_status:
        event_service.create_event(
            db,
            incident.id,
            EventType.status_changed,
            f"Status changed from {old_status.value} to {incident.status.value}",
        )
    return incident


def delete_incident(db: Session, incident: Incident) -> None:
    """Delete an incident."""
    db.delete(incident)
    db.commit()

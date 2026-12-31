"""Incident CRUD endpoints. Handlers are thin; logic lives in the service."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.incident import (
    IncidentCreate,
    IncidentListItem,
    IncidentRead,
    IncidentUpdate,
    SimilarIncidentRead,
)
from app.schemas.event import IncidentEventRead
from app.schemas.relationship import RelationshipRead
from app.schemas.triage import TriageResultRead
from app.services import (
    event_service,
    incident_service,
    relationship_service,
    similarity_service,
    triage_service,
)
from app.services.ai_service import AIService, get_ai_service
from app.services.similarity_service import get_similarity_finder

# Number of nearest incidents considered for suggestion when creating one.
SUGGESTION_SEARCH_LIMIT = 5

router = APIRouter(prefix="/incidents", tags=["incidents"])


def _get_or_404(db: Session, incident_id: int):
    incident = incident_service.get_incident(db, incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found"
        )
    return incident


@router.post("", response_model=IncidentRead, status_code=status.HTTP_201_CREATED)
def create_incident(
    data: IncidentCreate,
    db: Session = Depends(get_db),
    ai_service: AIService = Depends(get_ai_service),
    find_similar=Depends(get_similarity_finder),
) -> IncidentRead:
    try:
        incident = incident_service.create_incident_with_embedding(
            db, data, ai_service
        )
    except Exception as exc:
        # Embedding generation depends on an upstream AI provider; if it fails,
        # the incident is not persisted (atomic create). Fail clearly for now —
        # no silent embedding-less incidents, no background retry yet.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate incident embedding.",
        ) from exc

    # Find nearest incidents; candidates above the threshold go through the
    # model duplicate check before being stored as suggestions.
    similar = find_similar(db, incident.id, limit=SUGGESTION_SEARCH_LIMIT)
    relationship_service.create_similarity_suggestions(
        db, incident.id, similar, checker=ai_service
    )
    return incident


@router.get("", response_model=list[IncidentListItem])
def list_incidents(db: Session = Depends(get_db)) -> list[IncidentListItem]:
    return incident_service.list_incidents(db)


@router.get("/{incident_id}", response_model=IncidentRead)
def get_incident(incident_id: int, db: Session = Depends(get_db)) -> IncidentRead:
    return _get_or_404(db, incident_id)


@router.get("/{incident_id}/similar", response_model=list[SimilarIncidentRead])
def get_similar_incidents(
    incident_id: int, limit: int = 5, db: Session = Depends(get_db)
) -> list[SimilarIncidentRead]:
    try:
        return similarity_service.find_similar_incidents(db, incident_id, limit)
    except similarity_service.IncidentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found"
        ) from exc
    except similarity_service.IncidentNotEmbeddedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Incident has no embedding yet.",
        ) from exc


@router.post(
    "/{incident_id}/analyze",
    response_model=TriageResultRead,
    status_code=status.HTTP_201_CREATED,
)
def analyze_incident(
    incident_id: int,
    db: Session = Depends(get_db),
    ai_service: AIService = Depends(get_ai_service),
    find_similar=Depends(get_similarity_finder),
) -> TriageResultRead:
    try:
        return triage_service.generate_and_store_triage_result(
            db, incident_id, ai_service, find_similar
        )
    except triage_service.IncidentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found"
        ) from exc
    except Exception as exc:
        # Triage depends on an upstream AI provider; fail clearly if it errors
        # or returns invalid output.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate triage result.",
        ) from exc


@router.get("/{incident_id}/triage", response_model=TriageResultRead)
def get_incident_triage(
    incident_id: int, db: Session = Depends(get_db)
) -> TriageResultRead:
    if incident_service.get_incident(db, incident_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found"
        )
    result = triage_service.get_latest_triage_result(db, incident_id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No triage result for this incident",
        )
    return result


@router.get("/{incident_id}/events", response_model=list[IncidentEventRead])
def get_incident_events(
    incident_id: int, db: Session = Depends(get_db)
) -> list[IncidentEventRead]:
    if incident_service.get_incident(db, incident_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found"
        )
    return event_service.get_events_for_incident(db, incident_id)


@router.get(
    "/{incident_id}/relationships", response_model=list[RelationshipRead]
)
def get_incident_relationships(
    incident_id: int, db: Session = Depends(get_db)
) -> list[RelationshipRead]:
    return relationship_service.get_relationships_for_incident(db, incident_id)


@router.patch("/{incident_id}", response_model=IncidentRead)
def update_incident(
    incident_id: int, data: IncidentUpdate, db: Session = Depends(get_db)
) -> IncidentRead:
    incident = _get_or_404(db, incident_id)
    return incident_service.update_incident(db, incident, data)


@router.delete("/{incident_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_incident(incident_id: int, db: Session = Depends(get_db)) -> None:
    incident = _get_or_404(db, incident_id)
    incident_service.delete_incident(db, incident)

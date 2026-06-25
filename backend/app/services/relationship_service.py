"""Persistence and updates for incident relationships (similarities).

Suggestions are created automatically during incident creation; users later
confirm or reject them (human-in-the-loop). No raw embeddings are involved.
"""

from collections.abc import Iterable, Sequence
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.incident_event import EventType
from app.models.incident_similarity import IncidentSimilarity, RelationshipType
from app.services import event_service

# Maps a confirmed relationship type to the timeline event it produces.
_RELATIONSHIP_TO_EVENT: dict[RelationshipType, EventType] = {
    RelationshipType.confirmed_duplicate: EventType.marked_duplicate,
    RelationshipType.related: EventType.marked_related,
    RelationshipType.rejected: EventType.relationship_rejected,
}

# Map a similarity classification to the suggestion relationship type. Only
# these classifications produce a stored suggestion; weak_match is ignored.
_CLASSIFICATION_TO_SUGGESTION: dict[str, RelationshipType] = {
    "likely_duplicate": RelationshipType.suggested_duplicate,
    "possibly_related": RelationshipType.suggested_related,
}


class SimilarMatch(Protocol):
    """Minimal shape consumed from similarity results (duck-typed)."""

    id: int
    similarity_score: float
    classification: str


class RelationshipNotFoundError(ValueError):
    """Raised when a relationship id does not exist."""


def create_similarity_suggestions(
    db: Session,
    source_incident_id: int,
    similar_incidents: Iterable[SimilarMatch],
) -> list[IncidentSimilarity]:
    """Persist suggestions for likely_duplicate / possibly_related matches.

    weak_match results are skipped. Returns the created rows.
    """
    created: list[IncidentSimilarity] = []
    for match in similar_incidents:
        relationship_type = _CLASSIFICATION_TO_SUGGESTION.get(match.classification)
        if relationship_type is None:
            continue  # weak_match (or anything else) is not stored
        suggestion = IncidentSimilarity(
            source_incident_id=source_incident_id,
            matched_incident_id=match.id,
            similarity_score=match.similarity_score,
            relationship_type=relationship_type,
            confirmed_by_user=False,
        )
        db.add(suggestion)
        created.append(suggestion)

    if created:
        db.commit()
        for suggestion in created:
            db.refresh(suggestion)
            event_service.create_event(
                db,
                source_incident_id,
                EventType.duplicate_suggested,
                f"Suggested {suggestion.relationship_type.value} with incident "
                f"#{suggestion.matched_incident_id} "
                f"(score {suggestion.similarity_score:.2f})",
            )
    return created


def get_relationships_for_incident(
    db: Session, incident_id: int
) -> Sequence[IncidentSimilarity]:
    """Return relationships where the incident is the source, best match first."""
    stmt = (
        select(IncidentSimilarity)
        .where(IncidentSimilarity.source_incident_id == incident_id)
        .order_by(
            IncidentSimilarity.similarity_score.desc(),
            IncidentSimilarity.id.asc(),
        )
    )
    return list(db.scalars(stmt).all())


def update_relationship(
    db: Session,
    relationship_id: int,
    relationship_type: RelationshipType,
    confirmed_by_user: bool = True,
) -> IncidentSimilarity:
    """Update a relationship's type/confirmation. Raises if it does not exist."""
    relationship = db.get(IncidentSimilarity, relationship_id)
    if relationship is None:
        raise RelationshipNotFoundError(
            f"Relationship {relationship_id} not found."
        )

    relationship.relationship_type = RelationshipType(relationship_type)
    relationship.confirmed_by_user = confirmed_by_user

    db.commit()
    db.refresh(relationship)

    event_type = _RELATIONSHIP_TO_EVENT.get(relationship.relationship_type)
    if event_type is not None:
        event_service.create_event(
            db,
            relationship.source_incident_id,
            event_type,
            f"Relationship #{relationship.id} set to "
            f"{relationship.relationship_type.value} for incident "
            f"#{relationship.matched_incident_id}",
        )
    return relationship

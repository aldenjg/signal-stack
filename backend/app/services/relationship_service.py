"""Persistence and updates for incident relationships (similarities).

Suggestions are created automatically during incident creation; users later
confirm or reject them (human-in-the-loop). No raw embeddings are involved.
"""

import logging
from collections.abc import Iterable, Sequence
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.incident import Incident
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

# Map a model duplicate-check verdict to the suggestion it produces.
# "unrelated" produces no suggestion.
_VERDICT_TO_SUGGESTION: dict[str, RelationshipType] = {
    "duplicate": RelationshipType.suggested_duplicate,
    "related": RelationshipType.suggested_related,
}

logger = logging.getLogger(__name__)


class SimilarMatch(Protocol):
    """Minimal shape consumed from similarity results (duck-typed)."""

    id: int
    similarity_score: float
    classification: str


class RelationshipNotFoundError(ValueError):
    """Raised when a relationship id does not exist."""


class DuplicateChecker(Protocol):
    """The part of AIService used here (duck-typed so tests can stub it)."""

    duplicate_check_model: str

    def check_duplicate(self, incident: Incident, candidate: Incident) -> dict: ...


def _decide_suggestion(
    db: Session,
    source: Incident | None,
    match: SimilarMatch,
    checker: DuplicateChecker | None,
) -> tuple[RelationshipType | None, str | None, str | None]:
    """Return (suggestion type or None to skip, ai_model, ai_reason).

    With a checker, the model's verdict decides; "unrelated" means no
    suggestion. If the check is unavailable or fails, fall back to the
    similarity-score classification so a provider outage never hides a match.
    """
    score_type = _CLASSIFICATION_TO_SUGGESTION.get(match.classification)
    if checker is None or source is None:
        return score_type, None, None

    candidate = db.get(Incident, match.id)
    if candidate is None:
        return score_type, None, None
    try:
        result = checker.check_duplicate(source, candidate)
    except Exception:
        logger.warning(
            "Duplicate check failed for incidents %s/%s; using score only.",
            source.id,
            match.id,
            exc_info=True,
        )
        return score_type, None, None

    return (
        _VERDICT_TO_SUGGESTION.get(result["verdict"]),
        checker.duplicate_check_model,
        result["reason"],
    )


def create_similarity_suggestions(
    db: Session,
    source_incident_id: int,
    similar_incidents: Iterable[SimilarMatch],
    checker: DuplicateChecker | None = None,
) -> list[IncidentSimilarity]:
    """Persist duplicate/related suggestions for the nearest incidents.

    Only matches at or above the candidate threshold (classification other
    than weak_match) are considered. With a ``checker``, each candidate is
    sent to the model duplicate check, which decides duplicate / related /
    unrelated and gives a reason; without one, or if the check fails, the
    score classification is used. Every suggestion still needs a person to
    confirm it. Returns the created rows.
    """
    candidates = [
        m for m in similar_incidents if m.classification in _CLASSIFICATION_TO_SUGGESTION
    ]
    source = db.get(Incident, source_incident_id) if checker and candidates else None

    created: list[IncidentSimilarity] = []
    for match in candidates:
        relationship_type, ai_model, ai_reason = _decide_suggestion(
            db, source, match, checker
        )
        if relationship_type is None:
            continue  # the model judged it unrelated
        suggestion = IncidentSimilarity(
            source_incident_id=source_incident_id,
            matched_incident_id=match.id,
            similarity_score=match.similarity_score,
            relationship_type=relationship_type,
            confirmed_by_user=False,
            ai_model=ai_model,
            ai_reason=ai_reason,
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
                f"(score {suggestion.similarity_score:.2f}, "
                f"{'model-checked' if suggestion.ai_model else 'score only'})",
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

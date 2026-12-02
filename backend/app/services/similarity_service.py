"""Embedding-based similarity search for incidents (pgvector).

Finds the nearest incidents to a source incident using pgvector cosine
distance. This phase only reads — it does not store relationships.

Note: the nearest-neighbor query relies on pgvector operators and therefore
only runs against Postgres. SQLite (used in unit tests) cannot execute it, so
the query construction and result mapping are isolated into helpers that are
tested independently; end-to-end ranking requires Postgres integration testing.
"""

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models.incident import Incident
from app.schemas.incident import SimilarIncidentRead

# Similarity thresholds (cosine similarity, where 1.0 is identical), calibrated
# for text-embedding-3-small with the labeled eval (backend/evals). On that set
# true duplicates scored 0.59-0.74 and unrelated pairs 0.29-0.59.
#
# POSSIBLY_RELATED_THRESHOLD is the candidate cut-off: anything at or above it
# is sent to the model duplicate check (or, if that check fails, suggested on
# score alone). Scores cannot separate duplicate from related, so
# LIKELY_DUPLICATE_THRESHOLD is deliberately strict and only matters for the
# score-only fallback and the "similar incidents" list.
# Re-run scripts/run_duplicate_eval.py after changing the embedding model.
LIKELY_DUPLICATE_THRESHOLD = 0.70
POSSIBLY_RELATED_THRESHOLD = 0.58


class IncidentNotFoundError(ValueError):
    """Raised when the source incident does not exist."""


class IncidentNotEmbeddedError(ValueError):
    """Raised when the source incident has no embedding to compare against."""


def classify_similarity(score: float) -> str:
    """Bucket a cosine similarity score into a relationship label."""
    if score >= LIKELY_DUPLICATE_THRESHOLD:
        return "likely_duplicate"
    if score >= POSSIBLY_RELATED_THRESHOLD:
        return "possibly_related"
    return "weak_match"


def _build_similar_query(
    source_id: int, source_embedding: list[float], limit: int
) -> Select:
    """Build the nearest-neighbor SELECT.

    Orders other embedded incidents by ascending cosine distance to the source
    embedding (nearest first), excluding the source itself.
    """
    distance = Incident.embedding.cosine_distance(source_embedding)
    return (
        select(Incident, distance.label("distance"))
        .where(Incident.id != source_id)
        .where(Incident.embedding.is_not(None))
        .order_by(distance)
        .limit(limit)
    )


def _to_similar_read(incident: Incident, distance: float) -> SimilarIncidentRead:
    """Map an incident + cosine distance into a SimilarIncidentRead.

    Cosine similarity = 1 - cosine distance.
    """
    score = 1.0 - float(distance)
    return SimilarIncidentRead(
        id=incident.id,
        title=incident.title,
        service_name=incident.service_name,
        status=incident.status,
        severity=incident.severity,
        similarity_score=score,
        classification=classify_similarity(score),
    )


def find_similar_incidents(
    db: Session, incident_id: int, limit: int = 5
) -> list[SimilarIncidentRead]:
    """Return the top ``limit`` incidents most similar to the source incident.

    Raises IncidentNotFoundError if the source does not exist, and
    IncidentNotEmbeddedError if it has no embedding yet.
    """
    source = db.get(Incident, incident_id)
    if source is None:
        raise IncidentNotFoundError(f"Incident {incident_id} not found.")
    if source.embedding is None:
        raise IncidentNotEmbeddedError(
            f"Incident {incident_id} has no embedding yet."
        )

    stmt = _build_similar_query(source.id, source.embedding, limit)
    rows = db.execute(stmt).all()
    return [_to_similar_read(incident, distance) for incident, distance in rows]


def get_similarity_finder():
    """FastAPI dependency returning the similarity finder callable.

    Injected so the pgvector query can be stubbed in tests (SQLite cannot run
    nearest-neighbor queries).
    """
    return find_similar_incidents

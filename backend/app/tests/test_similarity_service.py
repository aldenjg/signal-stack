"""Tests for the similarity service and the /similar endpoint.

pgvector nearest-neighbor execution requires Postgres, so the actual ranking is
not exercised here (SQLite cannot run vector operators). Instead we test the
pure logic (classification, result mapping) and the query construction, plus the
error paths that do not touch the vector query.
"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.models.incident import (
    EMBEDDING_DIMENSION,
    IncidentEnvironment,
    IncidentSeverity,
    IncidentStatus,
)
from app.schemas.incident import IncidentCreate
from app.services import incident_service, similarity_service


# --- classify_similarity -------------------------------------------------

@pytest.mark.parametrize(
    "score,expected",
    [
        (1.0, "likely_duplicate"),
        (0.95, "likely_duplicate"),
        (0.70, "likely_duplicate"),
        (0.6999, "possibly_related"),
        (0.65, "possibly_related"),
        (0.58, "possibly_related"),
        (0.5799, "weak_match"),
        (0.5, "weak_match"),
        (0.0, "weak_match"),
    ],
)
def test_classify_similarity_thresholds(score: float, expected: str) -> None:
    assert similarity_service.classify_similarity(score) == expected


# --- result mapping ------------------------------------------------------

def test_to_similar_read_shape_and_no_embedding() -> None:
    incident = SimpleNamespace(
        id=7,
        title="Checkout timeout",
        service_name="payments-api",
        status=IncidentStatus.resolved,
        severity=IncidentSeverity.high,
        embedding=[0.1] * EMBEDDING_DIMENSION,
    )

    read = similarity_service._to_similar_read(incident, distance=0.1)

    assert read.id == 7
    assert read.title == "Checkout timeout"
    assert read.service_name == "payments-api"
    assert read.status == IncidentStatus.resolved
    assert read.severity == IncidentSeverity.high
    # similarity = 1 - distance
    assert read.similarity_score == pytest.approx(0.9)
    assert read.classification == "likely_duplicate"
    # The embedding vector is never part of the response shape.
    assert "embedding" not in read.model_dump()


# --- query construction (compiled against the Postgres dialect) ----------

def test_build_similar_query_uses_cosine_distance_and_limits() -> None:
    stmt = similarity_service._build_similar_query(
        source_id=42, source_embedding=[0.0] * EMBEDDING_DIMENSION, limit=5
    )
    sql = str(stmt.compile(dialect=postgresql.dialect())).lower()

    # pgvector cosine distance operator, ordered nearest-first, capped, and the
    # source incident excluded with a non-null embedding filter.
    assert "<=>" in sql
    assert "order by" in sql
    assert "limit" in sql
    assert "incidents.id !=" in sql
    assert "embedding is not null" in sql


# --- error paths (do not touch the vector query) -------------------------

def test_missing_incident_returns_404(client: TestClient) -> None:
    response = client.get("/api/incidents/999999/similar")
    assert response.status_code == 404


def test_incident_without_embedding_returns_409(
    client: TestClient, db_session: Session
) -> None:
    # create_incident (not the API path) leaves embedding null.
    incident = incident_service.create_incident(
        db_session,
        IncidentCreate(
            title="No embedding here",
            service_name="orders-api",
            environment=IncidentEnvironment.staging,
        ),
    )

    response = client.get(f"/api/incidents/{incident.id}/similar")
    assert response.status_code == 409
    assert "embedding" in response.json()["detail"].lower()


def test_find_similar_raises_for_missing_source(db_session: Session) -> None:
    with pytest.raises(similarity_service.IncidentNotFoundError):
        similarity_service.find_similar_incidents(db_session, 123456)

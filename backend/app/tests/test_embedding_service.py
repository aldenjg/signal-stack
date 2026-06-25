"""Embedding service tests. Uses a stub AI service — no real OpenAI API."""

import pytest
from sqlalchemy.orm import Session

from app.models.incident import EMBEDDING_DIMENSION, IncidentEnvironment
from app.schemas.incident import IncidentCreate
from app.services import incident_service
from app.services.embedding_service import generate_and_store_incident_embedding


class _StubAIService:
    """Returns a fixed vector and records the text it was asked to embed."""

    def __init__(self, vector: list[float]) -> None:
        self.vector = vector
        self.seen_text: str | None = None

    def generate_embedding(self, text: str) -> list[float]:
        self.seen_text = text
        return self.vector


def _make_incident(db: Session):
    return incident_service.create_incident(
        db,
        IncidentCreate(
            title="Checkout API returning 500 errors",
            service_name="payments-api",
            environment=IncidentEnvironment.production,
            logs="TimeoutError: Stripe API exceeded 10s",
        ),
    )


def test_generate_and_store_sets_embedding(db_session: Session) -> None:
    incident = _make_incident(db_session)
    assert incident.embedding is None

    vector = [0.05] * EMBEDDING_DIMENSION
    stub = _StubAIService(vector)

    updated = generate_and_store_incident_embedding(
        db_session, incident.id, ai_service=stub
    )

    assert updated.id == incident.id
    assert updated.embedding is not None
    assert len(updated.embedding) == EMBEDDING_DIMENSION
    # It embedded the incident's combined_text.
    assert stub.seen_text == incident.combined_text


def test_missing_incident_raises_value_error(db_session: Session) -> None:
    stub = _StubAIService([0.0] * EMBEDDING_DIMENSION)

    with pytest.raises(ValueError):
        generate_and_store_incident_embedding(db_session, 999999, ai_service=stub)

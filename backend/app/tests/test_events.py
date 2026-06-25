"""Tests for the incident timeline events.

AI and similarity are stubbed via dependency overrides — no real OpenAI calls.
"""

from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.models.incident import IncidentEnvironment
from app.models.incident_similarity import IncidentSimilarity, RelationshipType
from app.schemas.incident import IncidentCreate
from app.services import incident_service
from app.services.ai_service import get_ai_service
from app.services.similarity_service import get_similarity_finder

INCIDENT_PAYLOAD = {
    "title": "Checkout API returning 500 errors",
    "service_name": "payments-api",
    "environment": "production",
    "logs": "TimeoutError: Stripe API exceeded 10s",
}


class StubTriageAI:
    triage_model = "stub-triage-model"

    def generate_triage_summary(self, incident, similar_incidents=None) -> dict:
        return {
            "summary": "Payments timing out.",
            "likely_root_cause": "Timeout; uncertain.",
            "suggested_severity": "high",
            "suggested_owner": "backend",
            "debugging_checklist": ["Check provider"],
        }


def _override_finder(matches: list[SimpleNamespace]) -> None:
    app.dependency_overrides[get_similarity_finder] = (
        lambda: (lambda db, incident_id, limit=5: matches)
    )


def _create_incident(client: TestClient) -> int:
    response = client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _event_types(client: TestClient, incident_id: int) -> list[str]:
    response = client.get(f"/api/incidents/{incident_id}/events")
    assert response.status_code == 200
    return [e["event_type"] for e in response.json()]


def test_creation_records_created_and_embedding_events(client: TestClient) -> None:
    incident_id = _create_incident(client)
    types = _event_types(client, incident_id)
    assert types == ["incident_created", "embedding_generated"]


def test_suggestions_record_duplicate_suggested_events(
    client: TestClient, db_session: Session
) -> None:
    dup = incident_service.create_incident(
        db_session,
        IncidentCreate(
            title="Existing dup",
            service_name="payments-api",
            environment=IncidentEnvironment.production,
        ),
    )
    _override_finder(
        [SimpleNamespace(id=dup.id, similarity_score=0.95, classification="likely_duplicate")]
    )

    incident_id = _create_incident(client)
    types = _event_types(client, incident_id)

    assert "duplicate_suggested" in types
    # Order: created, embedding, then suggestion.
    assert types == ["incident_created", "embedding_generated", "duplicate_suggested"]


def _make_relationship(db: Session) -> IncidentSimilarity:
    source = incident_service.create_incident(
        db,
        IncidentCreate(
            title="Source",
            service_name="payments-api",
            environment=IncidentEnvironment.production,
        ),
    )
    matched = incident_service.create_incident(
        db,
        IncidentCreate(
            title="Matched",
            service_name="payments-api",
            environment=IncidentEnvironment.production,
        ),
    )
    rel = IncidentSimilarity(
        source_incident_id=source.id,
        matched_incident_id=matched.id,
        similarity_score=0.9,
        relationship_type=RelationshipType.suggested_duplicate,
        confirmed_by_user=False,
    )
    db.add(rel)
    db.commit()
    db.refresh(rel)
    return rel


def test_confirm_duplicate_records_marked_duplicate_event(
    client: TestClient, db_session: Session
) -> None:
    rel = _make_relationship(db_session)
    client.patch(
        f"/api/relationships/{rel.id}",
        json={"relationship_type": "confirmed_duplicate"},
    )
    assert "marked_duplicate" in _event_types(client, rel.source_incident_id)


def test_related_records_marked_related_event(
    client: TestClient, db_session: Session
) -> None:
    rel = _make_relationship(db_session)
    client.patch(
        f"/api/relationships/{rel.id}", json={"relationship_type": "related"}
    )
    assert "marked_related" in _event_types(client, rel.source_incident_id)


def test_reject_records_relationship_rejected_event(
    client: TestClient, db_session: Session
) -> None:
    rel = _make_relationship(db_session)
    client.patch(
        f"/api/relationships/{rel.id}", json={"relationship_type": "rejected"}
    )
    assert "relationship_rejected" in _event_types(client, rel.source_incident_id)


def test_triage_generation_records_event(client: TestClient) -> None:
    incident_id = _create_incident(client)
    app.dependency_overrides[get_ai_service] = lambda: StubTriageAI()
    client.post(f"/api/incidents/{incident_id}/analyze")
    assert "triage_generated" in _event_types(client, incident_id)


def test_status_update_records_status_changed_event(client: TestClient) -> None:
    incident_id = _create_incident(client)
    client.patch(
        f"/api/incidents/{incident_id}", json={"status": "investigating"}
    )
    assert "status_changed" in _event_types(client, incident_id)


def test_events_in_chronological_order(client: TestClient) -> None:
    incident_id = _create_incident(client)
    client.patch(f"/api/incidents/{incident_id}", json={"status": "investigating"})

    response = client.get(f"/api/incidents/{incident_id}/events")
    events = response.json()
    types = [e["event_type"] for e in events]
    assert types == ["incident_created", "embedding_generated", "status_changed"]
    # ids strictly increasing (oldest to newest).
    ids = [e["id"] for e in events]
    assert ids == sorted(ids)


def test_events_missing_incident_returns_404(client: TestClient) -> None:
    response = client.get("/api/incidents/999999/events")
    assert response.status_code == 404

"""Incident CRUD tests. No AI/external calls."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.models.incident import EMBEDDING_DIMENSION, Incident
from app.services.ai_service import get_ai_service

VALID_PAYLOAD = {
    "title": "Checkout API returning 500 errors",
    "service_name": "payments-api",
    "environment": "production",
    "description": "Users cannot complete checkout.",
    "logs": "TimeoutError: request to Stripe API exceeded 10s",
    "stack_trace": 'File "checkout.py", line 84, in create_payment_intent',
    "reporter": "alice",
}


def _create(client: TestClient, **overrides) -> dict:
    payload = {**VALID_PAYLOAD, **overrides}
    response = client.post("/api/incidents", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_incident(client: TestClient) -> None:
    body = _create(client)
    assert body["id"] > 0
    assert body["title"] == VALID_PAYLOAD["title"]
    assert body["service_name"] == "payments-api"
    assert body["environment"] == "production"
    # Defaults applied.
    assert body["status"] == "open"
    assert body["severity"] == "medium"
    assert body["created_at"]
    assert body["updated_at"]


def test_create_does_not_require_embedding(client: TestClient) -> None:
    # No embedding is supplied or generated; creation still succeeds.
    body = _create(client)
    assert "embedding" not in body


def test_responses_do_not_expose_embedding(client: TestClient) -> None:
    created = _create(client)
    incident_id = created["id"]

    assert "embedding" not in created
    assert "embedding" not in client.get(f"/api/incidents/{incident_id}").json()
    list_items = client.get("/api/incidents").json()
    assert all("embedding" not in item for item in list_items)


def test_create_stores_embedding(client: TestClient, db_session: Session) -> None:
    created = _create(client)

    # The vector is persisted (but not exposed in the response).
    assert "embedding" not in created
    stored = db_session.get(Incident, created["id"])
    assert stored is not None
    assert stored.embedding is not None
    assert len(stored.embedding) == EMBEDDING_DIMENSION


def test_embedding_failure_fails_request_and_persists_nothing(
    client: TestClient, db_session: Session
) -> None:
    class _FailingAIService:
        def generate_embedding(self, text: str) -> list[float]:
            raise RuntimeError("AI provider unavailable")

    # Override just for this test; the client fixture clears overrides on
    # teardown. The GET below does not depend on the AI service.
    app.dependency_overrides[get_ai_service] = lambda: _FailingAIService()

    response = client.post("/api/incidents", json=VALID_PAYLOAD)

    assert response.status_code == 502
    # Atomic create: no embedding-less incident left behind.
    assert client.get("/api/incidents").json() == []
    assert db_session.query(Incident).count() == 0


def test_combined_text_is_generated(client: TestClient) -> None:
    body = _create(client)
    combined = body["combined_text"]
    assert "Title: Checkout API returning 500 errors" in combined
    assert "Service: payments-api" in combined
    assert "Environment: production" in combined
    assert "Description: Users cannot complete checkout." in combined
    assert "Logs: TimeoutError" in combined
    assert "Stack Trace:" in combined


def test_list_incidents(client: TestClient) -> None:
    _create(client, title="First")
    _create(client, title="Second")
    response = client.get("/api/incidents")
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 2
    # List items are the lightweight shape (no combined_text).
    assert "combined_text" not in items[0]
    assert {"id", "title", "service_name", "environment", "status", "severity"} <= items[0].keys()


def test_get_incident_by_id(client: TestClient) -> None:
    created = _create(client)
    response = client.get(f"/api/incidents/{created['id']}")
    assert response.status_code == 200
    assert response.json()["id"] == created["id"]


def test_get_incident_not_found(client: TestClient) -> None:
    response = client.get("/api/incidents/999999")
    assert response.status_code == 404


def test_update_incident_status_and_severity(client: TestClient) -> None:
    created = _create(client)
    response = client.patch(
        f"/api/incidents/{created['id']}",
        json={"status": "investigating", "severity": "high"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "investigating"
    assert body["severity"] == "high"


def test_update_regenerates_combined_text(client: TestClient) -> None:
    created = _create(client)
    response = client.patch(
        f"/api/incidents/{created['id']}",
        json={"title": "New title"},
    )
    assert response.status_code == 200
    assert "Title: New title" in response.json()["combined_text"]


def test_delete_incident(client: TestClient) -> None:
    created = _create(client)
    response = client.delete(f"/api/incidents/{created['id']}")
    assert response.status_code == 204
    assert client.get(f"/api/incidents/{created['id']}").status_code == 404


def test_invalid_severity_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/incidents", json={**VALID_PAYLOAD, "severity": "catastrophic"}
    )
    assert response.status_code == 422


def test_invalid_status_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/incidents", json={**VALID_PAYLOAD, "status": "on_fire"}
    )
    assert response.status_code == 422


def test_invalid_environment_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/incidents", json={**VALID_PAYLOAD, "environment": "mars"}
    )
    assert response.status_code == 422

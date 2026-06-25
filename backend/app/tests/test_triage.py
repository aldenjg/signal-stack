"""Tests for the triage endpoints and service.

The AI service is stubbed (no real OpenAI calls / no API key). Similarity is
stubbed by the conftest default (SQLite cannot run pgvector queries).
"""

from fastapi.testclient import TestClient

from app.main import app
from app.services.ai_service import get_ai_service

INCIDENT_PAYLOAD = {
    "title": "Checkout API returning 500 errors",
    "service_name": "payments-api",
    "environment": "production",
    "logs": "TimeoutError: Stripe API exceeded 10s",
}


class StubTriageAI:
    """Stub AIService exposing what the triage flow needs."""

    triage_model = "stub-triage-model"

    def __init__(self, result: dict) -> None:
        self.result = result

    def generate_triage_summary(self, incident, similar_incidents=None) -> dict:
        return self.result


class FailingTriageAI:
    triage_model = "stub-triage-model"

    def generate_triage_summary(self, incident, similar_incidents=None) -> dict:
        raise RuntimeError("AI provider unavailable")


def _triage_result(summary: str = "Payments are timing out.") -> dict:
    return {
        "summary": summary,
        "likely_root_cause": "Payment client timeout; cause uncertain.",
        "suggested_severity": "high",
        "suggested_owner": "backend",
        "debugging_checklist": ["Check provider status", "Review timeouts"],
    }


def _create_incident(client: TestClient) -> int:
    response = client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_analyze_stores_triage_result(client: TestClient) -> None:
    incident_id = _create_incident(client)

    app.dependency_overrides[get_ai_service] = lambda: StubTriageAI(_triage_result())
    response = client.post(f"/api/incidents/{incident_id}/analyze")

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["incident_id"] == incident_id
    assert body["summary"] == "Payments are timing out."
    assert body["suggested_severity"] == "high"
    assert body["suggested_owner"] == "backend"
    assert body["debugging_checklist"] == ["Check provider status", "Review timeouts"]
    assert body["model_name"] == "stub-triage-model"


def test_get_triage_returns_latest(client: TestClient) -> None:
    incident_id = _create_incident(client)

    app.dependency_overrides[get_ai_service] = lambda: StubTriageAI(
        _triage_result("first analysis")
    )
    client.post(f"/api/incidents/{incident_id}/analyze")

    app.dependency_overrides[get_ai_service] = lambda: StubTriageAI(
        _triage_result("second analysis")
    )
    client.post(f"/api/incidents/{incident_id}/analyze")

    response = client.get(f"/api/incidents/{incident_id}/triage")
    assert response.status_code == 200
    assert response.json()["summary"] == "second analysis"


def test_analyze_missing_incident_returns_404(client: TestClient) -> None:
    app.dependency_overrides[get_ai_service] = lambda: StubTriageAI(_triage_result())
    response = client.post("/api/incidents/999999/analyze")
    assert response.status_code == 404


def test_get_triage_missing_incident_returns_404(client: TestClient) -> None:
    response = client.get("/api/incidents/999999/triage")
    assert response.status_code == 404


def test_get_triage_without_result_returns_404(client: TestClient) -> None:
    incident_id = _create_incident(client)
    response = client.get(f"/api/incidents/{incident_id}/triage")
    assert response.status_code == 404


def test_analyze_ai_failure_returns_502(client: TestClient) -> None:
    incident_id = _create_incident(client)

    app.dependency_overrides[get_ai_service] = lambda: FailingTriageAI()
    response = client.post(f"/api/incidents/{incident_id}/analyze")

    assert response.status_code == 502
    # Nothing stored.
    assert client.get(f"/api/incidents/{incident_id}/triage").status_code == 404

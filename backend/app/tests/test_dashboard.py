"""Tests for the dashboard endpoints. No AI/external calls."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.incident import (
    IncidentEnvironment,
    IncidentSeverity,
    IncidentStatus,
)
from app.models.incident_similarity import IncidentSimilarity, RelationshipType
from app.schemas.incident import IncidentCreate
from app.services import incident_service


def _make(
    db: Session,
    title: str,
    service: str = "payments-api",
    status: IncidentStatus = IncidentStatus.open,
    severity: IncidentSeverity = IncidentSeverity.medium,
):
    return incident_service.create_incident(
        db,
        IncidentCreate(
            title=title,
            service_name=service,
            environment=IncidentEnvironment.production,
            status=status,
            severity=severity,
        ),
    )


def test_summary_counts(client: TestClient, db_session: Session) -> None:
    _make(db_session, "A", "payments-api", IncidentStatus.open, IncidentSeverity.high)
    _make(db_session, "B", "payments-api", IncidentStatus.investigating, IncidentSeverity.critical)
    _make(db_session, "C", "orders-api", IncidentStatus.resolved, IncidentSeverity.low)

    # Relationships: one suggested, one confirmed duplicate.
    db_session.add_all(
        [
            IncidentSimilarity(
                source_incident_id=1,
                matched_incident_id=2,
                similarity_score=0.9,
                relationship_type=RelationshipType.suggested_duplicate,
                confirmed_by_user=False,
            ),
            IncidentSimilarity(
                source_incident_id=1,
                matched_incident_id=3,
                similarity_score=0.95,
                relationship_type=RelationshipType.confirmed_duplicate,
                confirmed_by_user=True,
            ),
        ]
    )
    db_session.commit()

    body = client.get("/api/dashboard/summary").json()
    assert body["total_incidents"] == 3
    assert body["open_incidents"] == 1
    assert body["investigating_incidents"] == 1
    assert body["high_or_critical_incidents"] == 2
    assert body["suggested_relationships"] == 1
    assert body["confirmed_duplicates"] == 1
    assert body["most_affected_service"] == "payments-api"


def test_summary_empty(client: TestClient) -> None:
    body = client.get("/api/dashboard/summary").json()
    assert body["total_incidents"] == 0
    assert body["most_affected_service"] is None


def test_incidents_by_service(client: TestClient, db_session: Session) -> None:
    _make(db_session, "A", "payments-api")
    _make(db_session, "B", "payments-api")
    _make(db_session, "C", "orders-api")

    body = client.get("/api/dashboard/incidents-by-service").json()
    # Ordered most incidents first.
    assert body[0] == {"service_name": "payments-api", "count": 2}
    assert {"service_name": "orders-api", "count": 1} in body


def test_incidents_by_severity(client: TestClient, db_session: Session) -> None:
    _make(db_session, "A", severity=IncidentSeverity.high)
    _make(db_session, "B", severity=IncidentSeverity.high)
    _make(db_session, "C", severity=IncidentSeverity.low)

    body = client.get("/api/dashboard/incidents-by-severity").json()
    counts = {row["severity"]: row["count"] for row in body}
    assert counts["high"] == 2
    assert counts["low"] == 1
    # Ordered most incidents first.
    assert body[0]["severity"] == "high"


def test_recent_incidents_ordering(client: TestClient, db_session: Session) -> None:
    created = [_make(db_session, f"Incident {i}") for i in range(6)]
    last_id = created[-1].id

    body = client.get("/api/dashboard/recent").json()
    assert len(body) == 5
    # Newest first.
    assert body[0]["id"] == last_id
    ids = [row["id"] for row in body]
    assert ids == sorted(ids, reverse=True)
    # Lightweight shape (no embedding/combined_text).
    assert "embedding" not in body[0]
    assert "combined_text" not in body[0]

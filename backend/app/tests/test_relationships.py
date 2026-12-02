"""Tests for persisted incident relationships (suggestions + confirmation).

Similarity results are stubbed (SQLite cannot run pgvector nearest-neighbor
queries) by overriding the get_similarity_finder dependency. No real OpenAI
calls occur — the client fixture stubs the AI service too.
"""

from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.models.incident import IncidentEnvironment
from app.models.incident_similarity import IncidentSimilarity, RelationshipType
from app.schemas.incident import IncidentCreate
from app.services import incident_service
from app.services.similarity_service import get_similarity_finder

INCIDENT_PAYLOAD = {
    "title": "Checkout API returning 500 errors",
    "service_name": "payments-api",
    "environment": "production",
    "logs": "TimeoutError: Stripe API exceeded 10s",
}


def _override_finder(matches: list[SimpleNamespace]) -> None:
    """Make incident creation see ``matches`` as its similarity results."""
    app.dependency_overrides[get_similarity_finder] = (
        lambda: (lambda db, incident_id, limit=5: matches)
    )


def _seed_incident(db: Session, title: str) -> int:
    incident = incident_service.create_incident(
        db,
        IncidentCreate(
            title=title,
            service_name="payments-api",
            environment=IncidentEnvironment.production,
        ),
    )
    return incident.id


def test_creation_stores_strong_match_suggestions(
    client: TestClient, db_session: Session
) -> None:
    dup_id = _seed_incident(db_session, "Existing duplicate")
    related_id = _seed_incident(db_session, "Existing related")
    weak_id = _seed_incident(db_session, "Existing weak")

    _override_finder(
        [
            SimpleNamespace(id=dup_id, similarity_score=0.95, classification="likely_duplicate"),
            SimpleNamespace(id=related_id, similarity_score=0.84, classification="possibly_related"),
            SimpleNamespace(id=weak_id, similarity_score=0.50, classification="weak_match"),
        ]
    )

    created = client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    assert created.status_code == 201
    source_id = created.json()["id"]

    rels = client.get(f"/api/incidents/{source_id}/relationships").json()
    by_match = {r["matched_incident_id"]: r for r in rels}

    # Two suggestions stored; weak_match skipped.
    assert len(rels) == 2
    assert weak_id not in by_match
    assert by_match[dup_id]["relationship_type"] == "suggested_duplicate"
    assert by_match[related_id]["relationship_type"] == "suggested_related"
    assert by_match[dup_id]["confirmed_by_user"] is False
    # No embedding leaks into relationship responses.
    assert all("embedding" not in r for r in rels)


def test_weak_match_only_stores_nothing(
    client: TestClient, db_session: Session
) -> None:
    weak_id = _seed_incident(db_session, "Existing weak")
    _override_finder(
        [SimpleNamespace(id=weak_id, similarity_score=0.4, classification="weak_match")]
    )

    created = client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    source_id = created.json()["id"]

    rels = client.get(f"/api/incidents/{source_id}/relationships").json()
    assert rels == []


def test_get_relationships_for_incident(
    client: TestClient, db_session: Session
) -> None:
    source_id = _seed_incident(db_session, "Source")
    matched_id = _seed_incident(db_session, "Matched")
    rel = IncidentSimilarity(
        source_incident_id=source_id,
        matched_incident_id=matched_id,
        similarity_score=0.91,
        relationship_type=RelationshipType.suggested_duplicate,
        confirmed_by_user=False,
    )
    db_session.add(rel)
    db_session.commit()

    rels = client.get(f"/api/incidents/{source_id}/relationships").json()
    assert len(rels) == 1
    assert rels[0]["matched_incident_id"] == matched_id
    assert rels[0]["relationship_type"] == "suggested_duplicate"


def _make_relationship(db: Session) -> int:
    source_id = _seed_incident(db, "Source")
    matched_id = _seed_incident(db, "Matched")
    rel = IncidentSimilarity(
        source_incident_id=source_id,
        matched_incident_id=matched_id,
        similarity_score=0.9,
        relationship_type=RelationshipType.suggested_duplicate,
        confirmed_by_user=False,
    )
    db.add(rel)
    db.commit()
    db.refresh(rel)
    return rel.id


def test_update_relationship_to_confirmed_duplicate(
    client: TestClient, db_session: Session
) -> None:
    rel_id = _make_relationship(db_session)
    response = client.patch(
        f"/api/relationships/{rel_id}",
        json={"relationship_type": "confirmed_duplicate"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["relationship_type"] == "confirmed_duplicate"
    assert body["confirmed_by_user"] is True


def test_update_relationship_to_related(
    client: TestClient, db_session: Session
) -> None:
    rel_id = _make_relationship(db_session)
    response = client.patch(
        f"/api/relationships/{rel_id}", json={"relationship_type": "related"}
    )
    assert response.status_code == 200
    assert response.json()["relationship_type"] == "related"


def test_update_relationship_to_rejected(
    client: TestClient, db_session: Session
) -> None:
    rel_id = _make_relationship(db_session)
    response = client.patch(
        f"/api/relationships/{rel_id}", json={"relationship_type": "rejected"}
    )
    assert response.status_code == 200
    assert response.json()["relationship_type"] == "rejected"


def test_update_relationship_invalid_type_rejected(
    client: TestClient, db_session: Session
) -> None:
    rel_id = _make_relationship(db_session)
    # suggested_duplicate is a valid model value but not a user-settable one.
    response = client.patch(
        f"/api/relationships/{rel_id}",
        json={"relationship_type": "suggested_duplicate"},
    )
    assert response.status_code == 422

    # Outright invalid value also rejected.
    response = client.patch(
        f"/api/relationships/{rel_id}", json={"relationship_type": "banana"}
    )
    assert response.status_code == 422


def test_update_missing_relationship_returns_404(client: TestClient) -> None:
    response = client.patch(
        "/api/relationships/999999", json={"relationship_type": "rejected"}
    )
    assert response.status_code == 404


# --- model duplicate check -------------------------------------------------


def _use_ai_stub(stub) -> None:
    from app.services.ai_service import get_ai_service

    app.dependency_overrides[get_ai_service] = lambda: stub


def test_model_verdict_decides_suggestion_and_stores_reason(
    client: TestClient, db_session: Session
) -> None:
    from app.tests.conftest import StubAIService

    dup_id = _seed_incident(db_session, "Scores as related, model says duplicate")
    unrelated_id = _seed_incident(db_session, "Scores as duplicate, model says unrelated")
    stub = StubAIService(
        verdicts={
            dup_id: {"verdict": "duplicate", "reason": "Same Stripe timeouts."},
            unrelated_id: {"verdict": "unrelated", "reason": "Different cause."},
        }
    )
    _use_ai_stub(stub)
    _override_finder(
        [
            SimpleNamespace(id=dup_id, similarity_score=0.62, classification="possibly_related"),
            SimpleNamespace(id=unrelated_id, similarity_score=0.75, classification="likely_duplicate"),
        ]
    )

    source_id = client.post("/api/incidents", json=INCIDENT_PAYLOAD).json()["id"]
    rels = client.get(f"/api/incidents/{source_id}/relationships").json()

    # The model's "unrelated" verdict means no suggestion is stored.
    assert [r["matched_incident_id"] for r in rels] == [dup_id]
    rel = rels[0]
    assert rel["relationship_type"] == "suggested_duplicate"
    assert rel["ai_model"] == "stub-check-model"
    assert rel["ai_reason"] == "Same Stripe timeouts."
    # Still needs a person to confirm it.
    assert rel["confirmed_by_user"] is False


def test_weak_matches_are_never_sent_to_the_model(
    client: TestClient, db_session: Session
) -> None:
    from app.tests.conftest import StubAIService

    weak_id = _seed_incident(db_session, "Weak")
    stub = StubAIService(verdicts={})
    _use_ai_stub(stub)
    _override_finder(
        [SimpleNamespace(id=weak_id, similarity_score=0.3, classification="weak_match")]
    )

    client.post("/api/incidents", json=INCIDENT_PAYLOAD)

    assert stub.checked_ids == []


def test_failed_model_check_falls_back_to_score(
    client: TestClient, db_session: Session
) -> None:
    # The default client stub's check_duplicate raises (provider unavailable).
    related_id = _seed_incident(db_session, "Related")
    _override_finder(
        [SimpleNamespace(id=related_id, similarity_score=0.62, classification="possibly_related")]
    )

    created = client.post("/api/incidents", json=INCIDENT_PAYLOAD)
    assert created.status_code == 201
    rels = client.get(f"/api/incidents/{created.json()['id']}/relationships").json()

    assert len(rels) == 1
    assert rels[0]["relationship_type"] == "suggested_related"
    assert rels[0]["ai_model"] is None
    assert rels[0]["ai_reason"] is None

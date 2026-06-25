"""Development-only integration check for pgvector similarity search.

Seeds a few incidents with deterministic, controlled embeddings directly into
the real database (Postgres + pgvector), then exercises the live similarity and
relationship services and prints the results. This is the easiest way to verify
real nearest-neighbor behavior that SQLite unit tests cannot cover.

NO OpenAI calls are made — embeddings are hand-built fake vectors.

Run it against a running Docker Postgres:

    cd backend
    python scripts/seed_similarity_demo.py

This script is for local development only. It is not imported by the app, is not
part of production startup, and no tests depend on it.
"""

import os
import sys

# Make the `app` package importable when run as `python scripts/...`.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select

from app.database import SessionLocal
from app.models.incident import (
    EMBEDDING_DIMENSION,
    Incident,
    IncidentEnvironment,
    IncidentSeverity,
    IncidentStatus,
)
from app.models.incident_similarity import IncidentSimilarity
from app.services import incident_service, relationship_service, similarity_service

# All records created by this script carry this marker so re-runs are safe.
DEMO_REPORTER = "seed-script"


def _vector(*hot_indices_with_weights: tuple[int, float]) -> list[float]:
    """Build a deterministic embedding of length EMBEDDING_DIMENSION.

    Sets the given (index, weight) pairs; everything else is 0.0. Vectors that
    share dominant indices end up close under cosine distance; vectors with
    different dominant indices end up far apart.
    """
    vec = [0.0] * EMBEDDING_DIMENSION
    for index, weight in hot_indices_with_weights:
        vec[index] = weight
    return vec


# Two payment incidents point at (almost) the same direction -> very similar.
PAYMENT_A_EMBEDDING = _vector((0, 1.0), (1, 0.10))
PAYMENT_B_EMBEDDING = _vector((0, 1.0), (1, 0.12), (2, 0.02))
# Different dominant axes -> far from the payment cluster and each other.
DATABASE_EMBEDDING = _vector((100, 1.0), (101, 0.05))
FRONTEND_EMBEDDING = _vector((300, 1.0), (301, 0.05))


def clear_demo_records(db) -> None:
    """Remove any incidents/relationships from a previous run of this script."""
    demo_ids = list(
        db.scalars(
            select(Incident.id).where(Incident.reporter == DEMO_REPORTER)
        ).all()
    )
    if demo_ids:
        # Delete relationships first (they reference incidents). There is no ORM
        # relationship() between IncidentSimilarity and Incident, so the session
        # has no dependency info to order these deletes itself. flush() forces
        # the relationship rows to be deleted before the incidents they point at,
        # avoiding a foreign-key violation.
        for rel in db.scalars(
            select(IncidentSimilarity).where(
                (IncidentSimilarity.source_incident_id.in_(demo_ids))
                | (IncidentSimilarity.matched_incident_id.in_(demo_ids))
            )
        ).all():
            db.delete(rel)
        db.flush()
        for incident in db.scalars(
            select(Incident).where(Incident.id.in_(demo_ids))
        ).all():
            db.delete(incident)
        db.commit()
    print(f"Cleared {len(demo_ids)} demo incident(s) from a previous run.")


def seed_incident(
    db,
    title: str,
    service_name: str,
    environment: IncidentEnvironment,
    logs: str,
    embedding: list[float],
) -> Incident:
    """Create one incident with a controlled embedding (no AI call)."""
    incident = Incident(
        title=f"[DEMO] {title}",
        service_name=service_name,
        environment=environment,
        description=None,
        logs=logs,
        stack_trace=None,
        status=IncidentStatus.open,
        severity=IncidentSeverity.high,
        reporter=DEMO_REPORTER,
        combined_text="",
    )
    incident.combined_text = incident_service.build_combined_text(incident)
    incident.embedding = embedding
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident


def main() -> None:
    db = SessionLocal()
    try:
        clear_demo_records(db)

        payment_a = seed_incident(
            db,
            "Checkout API returning 500 errors",
            "payments-api",
            IncidentEnvironment.production,
            "TimeoutError: request to Stripe API exceeded 10s",
            PAYMENT_A_EMBEDDING,
        )
        payment_b = seed_incident(
            db,
            "Users unable to complete payments",
            "payments-api",
            IncidentEnvironment.production,
            "Payment provider request timed out after retries",
            PAYMENT_B_EMBEDDING,
        )
        db_incident = seed_incident(
            db,
            "Database connection pool exhausted",
            "orders-api",
            IncidentEnvironment.production,
            "Postgres max connections reached during high traffic",
            DATABASE_EMBEDDING,
        )
        frontend_incident = seed_incident(
            db,
            "TypeError: cannot read property 'id' of undefined",
            "web-frontend",
            IncidentEnvironment.production,
            "Uncaught TypeError in ProfilePage render",
            FRONTEND_EMBEDDING,
        )

        print("\nSeeded demo incidents:")
        for inc in (payment_a, payment_b, db_incident, frontend_incident):
            print(f"  #{inc.id} {inc.title}  ({inc.service_name})")

        # --- Live pgvector similarity search for one payment incident -------
        print(f"\nSimilarity search for source incident #{payment_a.id} "
              f"({payment_a.title}):")
        matches = similarity_service.find_similar_incidents(
            db, payment_a.id, limit=5
        )
        if not matches:
            print("  (no matches)")
        for m in matches:
            print(
                f"  -> #{m.id} {m.title}\n"
                f"       score={m.similarity_score:.4f}  "
                f"classification={m.classification}"
            )

        # --- Verify suggestion persistence via the relationship service -----
        created = relationship_service.create_similarity_suggestions(
            db, payment_a.id, matches
        )
        print(f"\nPersisted {len(created)} suggestion(s) for #{payment_a.id} "
              f"(weak matches skipped).")

        stored = relationship_service.get_relationships_for_incident(
            db, payment_a.id
        )
        print(f"Relationships now stored for #{payment_a.id}:")
        for rel in stored:
            print(
                f"  rel#{rel.id} -> incident #{rel.matched_incident_id}  "
                f"type={rel.relationship_type.value}  "
                f"score={rel.similarity_score:.4f}  "
                f"confirmed={rel.confirmed_by_user}"
            )

        print("\nDone. (Demo records are marked reporter='seed-script' and are "
              "cleared on the next run.)")
    finally:
        db.close()


if __name__ == "__main__":
    main()

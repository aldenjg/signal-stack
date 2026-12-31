"""Shared test fixtures.

Backs the app with an in-memory SQLite database and overrides the get_db
dependency, so tests never touch Postgres or any external service.
"""

import os
from collections.abc import Generator

# Point the app at SQLite before any app module imports, so the module-level
# engine in app.database does not require the Postgres driver during tests.
os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Import the models package first so models register with Base.metadata; then
# import the FastAPI app last so the name `app` resolves to the instance.
import app.models  # noqa: F401
from app.database import Base, get_db
from app.main import app
from app.models.incident import EMBEDDING_DIMENSION
from app.services.ai_service import get_ai_service
from app.services.similarity_service import get_similarity_finder


class StubAIService:
    """Deterministic stand-in for AIService used in API tests.

    Returns a fixed-length vector so the real OpenAI client is never built and
    no API key is required.
    """

    duplicate_check_model = "stub-check-model"

    def __init__(
        self,
        vector: list[float] | None = None,
        verdicts: dict[int, dict] | None = None,
    ) -> None:
        self.vector = vector or [0.01] * EMBEDDING_DIMENSION
        # Duplicate-check results keyed by candidate incident id. When None,
        # check_duplicate fails like an unavailable provider, so suggestions
        # fall back to the similarity-score classification.
        self.verdicts = verdicts
        self.checked_ids: list[int] = []

    def generate_embedding(self, text: str) -> list[float]:
        if not text or not text.strip():
            raise ValueError("Cannot generate an embedding for empty text.")
        return self.vector

    def check_duplicate(self, incident, candidate) -> dict:
        self.checked_ids.append(candidate.id)
        if self.verdicts is None:
            raise RuntimeError("Duplicate check unavailable (stub).")
        return self.verdicts[candidate.id]


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=engine
    )
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    # Default to a working stub AI service so creation succeeds without the real
    # OpenAI API. Individual tests can override get_ai_service to simulate
    # failures.
    app.dependency_overrides[get_ai_service] = lambda: StubAIService()
    # Default similarity finder returns no matches (SQLite cannot run pgvector
    # queries). Tests that exercise suggestions override this with canned data.
    app.dependency_overrides[get_similarity_finder] = (
        lambda: lambda db, incident_id, limit=5: []
    )
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()

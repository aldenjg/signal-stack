"""Application settings, loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application configuration.

    Values are read from environment variables (and a local .env file when
    present). See .env.example for the full list.
    """

    environment: str = "development"
    database_url: str = (
        "postgresql+psycopg://signalstack:signalstack@localhost:5432/signalstack"
    )
    frontend_url: str = "http://localhost:5173"

    # AI provider. Never call the real API in tests.
    openai_api_key: str = ""
    # Embedding model. Its output size must match models.EMBEDDING_DIMENSION.
    embedding_model: str = "text-embedding-3-small"
    # Chat model used for structured triage generation.
    triage_model: str = "gpt-5.4-mini"
    # Chat model that decides duplicate / related / unrelated for each
    # vector-search candidate.
    duplicate_check_model: str = "gpt-5.4-mini"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins(self) -> list[str]:
        """CORS origins derived from the configured frontend URL(s)."""
        return [origin.strip() for origin in self.frontend_url.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()

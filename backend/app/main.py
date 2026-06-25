"""FastAPI application entrypoint.

Wires up CORS and routers. Business logic lives in services, not here.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import dashboard, health, incidents, relationships

settings = get_settings()

app = FastAPI(
    title="SignalStack API",
    description="AI incident triage with embedding-based duplicate detection.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/api")
app.include_router(incidents.router, prefix="/api")
app.include_router(relationships.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")

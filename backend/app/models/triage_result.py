"""TriageResult model: AI-generated triage output for an incident.

An incident may accumulate multiple triage results over time; the API returns
the latest. The debugging checklist is stored as JSON.
"""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class TriageResult(Base):
    """A single AI triage result for an incident."""

    __tablename__ = "triage_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id"), nullable=False, index=True
    )

    summary: Mapped[str] = mapped_column(Text, nullable=False)
    likely_root_cause: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_severity: Mapped[str] = mapped_column(String(20), nullable=False)
    suggested_owner: Mapped[str] = mapped_column(String(20), nullable=False)
    # List of checklist step strings, stored as JSON.
    debugging_checklist: Mapped[list[str]] = mapped_column(JSON, nullable=False)

    model_name: Mapped[str] = mapped_column(String(100), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

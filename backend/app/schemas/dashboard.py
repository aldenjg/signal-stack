"""Pydantic schemas for dashboard responses."""

from pydantic import BaseModel


class DashboardSummary(BaseModel):
    """Aggregate counts for the dashboard summary cards."""

    total_incidents: int
    open_incidents: int
    investigating_incidents: int
    high_or_critical_incidents: int
    suggested_relationships: int
    confirmed_duplicates: int
    most_affected_service: str | None


class DashboardServiceCount(BaseModel):
    """Incident count for a single service."""

    service_name: str
    count: int


class DashboardSeverityCount(BaseModel):
    """Incident count for a single severity."""

    severity: str
    count: int

"""Read-only aggregation queries for the dashboard."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.incident import Incident, IncidentSeverity, IncidentStatus
from app.models.incident_similarity import IncidentSimilarity, RelationshipType
from app.schemas.dashboard import (
    DashboardServiceCount,
    DashboardSeverityCount,
    DashboardSummary,
)

_SUGGESTED_TYPES = (
    RelationshipType.suggested_duplicate,
    RelationshipType.suggested_related,
)
_HIGH_SEVERITIES = (IncidentSeverity.high, IncidentSeverity.critical)


def _count(db: Session, *conditions) -> int:
    stmt = select(func.count()).select_from(Incident)
    for condition in conditions:
        stmt = stmt.where(condition)
    return db.scalar(stmt) or 0


def get_summary(db: Session) -> DashboardSummary:
    """Aggregate counts for the summary cards."""
    total = _count(db)
    open_count = _count(db, Incident.status == IncidentStatus.open)
    investigating = _count(db, Incident.status == IncidentStatus.investigating)
    high_or_critical = _count(db, Incident.severity.in_(_HIGH_SEVERITIES))

    suggested = (
        db.scalar(
            select(func.count())
            .select_from(IncidentSimilarity)
            .where(IncidentSimilarity.relationship_type.in_(_SUGGESTED_TYPES))
        )
        or 0
    )
    confirmed_duplicates = (
        db.scalar(
            select(func.count())
            .select_from(IncidentSimilarity)
            .where(
                IncidentSimilarity.relationship_type
                == RelationshipType.confirmed_duplicate
            )
        )
        or 0
    )

    most_affected = db.execute(
        select(Incident.service_name, func.count(Incident.id).label("c"))
        .group_by(Incident.service_name)
        .order_by(func.count(Incident.id).desc(), Incident.service_name.asc())
        .limit(1)
    ).first()

    return DashboardSummary(
        total_incidents=total,
        open_incidents=open_count,
        investigating_incidents=investigating,
        high_or_critical_incidents=high_or_critical,
        suggested_relationships=suggested,
        confirmed_duplicates=confirmed_duplicates,
        most_affected_service=most_affected[0] if most_affected else None,
    )


def get_incidents_by_service(db: Session) -> list[DashboardServiceCount]:
    """Incident counts grouped by service, most incidents first."""
    rows = db.execute(
        select(Incident.service_name, func.count(Incident.id))
        .group_by(Incident.service_name)
        .order_by(func.count(Incident.id).desc(), Incident.service_name.asc())
    ).all()
    return [
        DashboardServiceCount(service_name=name, count=count)
        for name, count in rows
    ]


def get_incidents_by_severity(db: Session) -> list[DashboardSeverityCount]:
    """Incident counts grouped by severity, most incidents first."""
    rows = db.execute(
        select(Incident.severity, func.count(Incident.id))
        .group_by(Incident.severity)
        .order_by(func.count(Incident.id).desc())
    ).all()
    return [
        DashboardSeverityCount(
            severity=getattr(severity, "value", severity), count=count
        )
        for severity, count in rows
    ]


def get_recent_incidents(db: Session, limit: int = 5) -> list[Incident]:
    """Return the latest incidents, newest first."""
    stmt = (
        select(Incident)
        .order_by(Incident.created_at.desc(), Incident.id.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt).all())

"""Dashboard endpoints. Handlers are thin; aggregation lives in the service."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.dashboard import (
    DashboardServiceCount,
    DashboardSeverityCount,
    DashboardSummary,
)
from app.schemas.incident import IncidentListItem
from app.services import dashboard_service

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def get_summary(db: Session = Depends(get_db)) -> DashboardSummary:
    return dashboard_service.get_summary(db)


@router.get("/incidents-by-service", response_model=list[DashboardServiceCount])
def incidents_by_service(
    db: Session = Depends(get_db),
) -> list[DashboardServiceCount]:
    return dashboard_service.get_incidents_by_service(db)


@router.get("/incidents-by-severity", response_model=list[DashboardSeverityCount])
def incidents_by_severity(
    db: Session = Depends(get_db),
) -> list[DashboardSeverityCount]:
    return dashboard_service.get_incidents_by_severity(db)


@router.get("/recent", response_model=list[IncidentListItem])
def recent_incidents(db: Session = Depends(get_db)) -> list[IncidentListItem]:
    return dashboard_service.get_recent_incidents(db)

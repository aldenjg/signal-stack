"""Relationship endpoints. Handlers are thin; logic lives in the service."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.incident_similarity import RelationshipType
from app.schemas.relationship import RelationshipRead, RelationshipUpdate
from app.services import relationship_service

router = APIRouter(prefix="/relationships", tags=["relationships"])


@router.patch("/{relationship_id}", response_model=RelationshipRead)
def update_relationship(
    relationship_id: int,
    data: RelationshipUpdate,
    db: Session = Depends(get_db),
) -> RelationshipRead:
    try:
        return relationship_service.update_relationship(
            db,
            relationship_id,
            RelationshipType(data.relationship_type.value),
            confirmed_by_user=data.confirmed_by_user,
        )
    except relationship_service.RelationshipNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Relationship not found"
        ) from exc

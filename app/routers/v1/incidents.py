from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser, require_role
from app.models.user import User
from app.schema.incident import IncidentCreate, IncidentNoteCreate, IncidentResponse, IncidentStatusChange
from app.services.incident_service import (
    add_note, change_status, create_incident, get_incident, list_incidents, notify_managers, notify_reporter,
)

router = APIRouter()
Manager = Annotated[User, Depends(require_role("super_admin", "manager"))]
Db = Annotated[AsyncSession, Depends(get_db)]


@router.post("/incidents", response_model=IncidentResponse, status_code=status.HTTP_201_CREATED)
async def create_incident_endpoint(
    data: IncidentCreate, background_tasks: BackgroundTasks, db: Db, current_user: CurrentUser,
):
    incident = await create_incident(db, current_user, data)
    background_tasks.add_task(notify_managers, incident)
    return incident


# Mes rapports ; tous pour un manager
@router.get("/incidents", response_model=list[IncidentResponse])
async def list_incidents_endpoint(db: Db, current_user: CurrentUser):
    return await list_incidents(db, current_user)


@router.get("/incidents/{incident_id}", response_model=IncidentResponse)
async def get_incident_endpoint(incident_id: UUID, db: Db, current_user: CurrentUser):
    return await get_incident(db, current_user, incident_id)


@router.post("/incidents/{incident_id}/status", response_model=IncidentResponse)
async def change_status_endpoint(
    incident_id: UUID, data: IncidentStatusChange, background_tasks: BackgroundTasks, db: Db, current_user: Manager,
):
    incident = await change_status(db, current_user, incident_id, data.status)
    background_tasks.add_task(notify_reporter, incident, current_user.id)
    return incident


@router.post("/incidents/{incident_id}/notes", response_model=IncidentResponse, status_code=status.HTTP_201_CREATED)
async def add_note_endpoint(incident_id: UUID, data: IncidentNoteCreate, db: Db, current_user: Manager):
    return await add_note(db, current_user, incident_id, data.text)

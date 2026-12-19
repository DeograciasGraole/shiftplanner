from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser, require_role
from app.models.user import User
from app.schema.schedule import (
    ClaimDecision, ImportResult, ScheduleCreate, ScheduleHistoryResponse, ScheduleResponse, ScheduleUpdate,
    WeekCopy, WeekCopyResult,
)
from app.services.schedule_service import (
    cancel_claim, claim_schedule, copy_week, create_schedule, decide_claim, delete_schedule, import_workbook,
    list_schedules, my_schedules, schedule_history, update_schedule,
)

router = APIRouter()
Manager = Annotated[User, Depends(require_role("super_admin", "manager"))]
Db = Annotated[AsyncSession, Depends(get_db)]
MAX_IMPORT_BYTES = 10 * 1024 * 1024


# Planning d'une semaine (ou d'une période) : une maison, ou toutes celles que l'on voit
@router.get("/schedules", response_model=list[ScheduleResponse])
async def list_schedules_endpoint(
    db: Db, current_user: CurrentUser,
    start: Annotated[date, Query()], end: Annotated[date, Query()],
    site_id: Annotated[UUID | None, Query()] = None, pending_claims: Annotated[bool, Query()] = False,
):
    return await list_schedules(db, current_user, start, end, site_id, pending_claims)


# Mes shifts
@router.get("/schedules/me", response_model=list[ScheduleResponse])
async def my_schedules_endpoint(
    db: Db, current_user: CurrentUser,
    start: Annotated[date, Query()], end: Annotated[date, Query()],
):
    return await my_schedules(db, current_user, start, end)


@router.post("/schedules", response_model=ScheduleResponse, status_code=status.HTTP_201_CREATED)
async def create_schedule_endpoint(data: ScheduleCreate, db: Db, current_user: Manager):
    return await create_schedule(db, data, current_user)


@router.post("/schedules/copy-week", response_model=WeekCopyResult)
async def copy_week_endpoint(data: WeekCopy, db: Db, current_user: Manager):
    return await copy_week(db, data)


# Import du classeur Excel « NH Schedules » ; preview=true montre le résultat sans rien changer
@router.post("/schedules/import", response_model=ImportResult)
async def import_schedules_endpoint(
    db: Db, current_user: Manager,
    file: Annotated[UploadFile, File()],
    from_date: Annotated[date | None, Query()] = None,
    preview: Annotated[bool, Query()] = False,
):
    data = await file.read(MAX_IMPORT_BYTES + 1)
    if len(data) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="The file is larger than 10 MB.")
    return await import_workbook(db, data, current_user, from_date, preview)


@router.patch("/schedules/{schedule_id}", response_model=ScheduleResponse)
async def update_schedule_endpoint(schedule_id: UUID, data: ScheduleUpdate, db: Db, current_user: Manager):
    return await update_schedule(db, schedule_id, data, current_user)


@router.delete("/schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_schedule_endpoint(schedule_id: UUID, db: Db, current_user: Manager):
    await delete_schedule(db, schedule_id)


@router.get("/schedules/{schedule_id}/history", response_model=list[ScheduleHistoryResponse])
async def schedule_history_endpoint(schedule_id: UUID, db: Db, current_user: CurrentUser):
    return await schedule_history(db, schedule_id, current_user)


# Open shifts : le DSP demande, le manager accepte ou refuse
@router.post("/schedules/{schedule_id}/claim", response_model=ScheduleResponse)
async def claim_schedule_endpoint(schedule_id: UUID, db: Db, current_user: CurrentUser):
    return await claim_schedule(db, schedule_id, current_user)


@router.delete("/schedules/{schedule_id}/claim", response_model=ScheduleResponse)
async def cancel_claim_endpoint(schedule_id: UUID, db: Db, current_user: CurrentUser):
    return await cancel_claim(db, schedule_id, current_user)


@router.post("/schedules/{schedule_id}/claim/decision", response_model=ScheduleResponse)
async def decide_claim_endpoint(schedule_id: UUID, data: ClaimDecision, db: Db, current_user: Manager):
    return await decide_claim(db, schedule_id, data, current_user)

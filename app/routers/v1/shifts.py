from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser, require_role
from app.models.user import User
from app.schema.shift import ClockIn, ClockOut, ShiftResponse
from app.services.shift_service import active_shift, clock_in, clock_out, my_shifts, site_shifts

router = APIRouter()
Manager = Annotated[User, Depends(require_role("super_admin", "manager"))]
Db = Annotated[AsyncSession, Depends(get_db)]


# Arrivée : l'heure est celle du serveur, la position doit être à la maison
@router.post("/shifts/clock-in", response_model=ShiftResponse, status_code=status.HTTP_201_CREATED)
async def clock_in_endpoint(data: ClockIn, db: Db, current_user: CurrentUser):
    return await clock_in(db, data, current_user)


# Départ : note du jour obligatoire, 24 h au plus
@router.post("/shifts/{shift_id}/clock-out", response_model=ShiftResponse)
async def clock_out_endpoint(shift_id: UUID, data: ClockOut, db: Db, current_user: CurrentUser):
    return await clock_out(db, shift_id, data, current_user)


# Mon shift en cours (null si je ne suis pas pointé)
@router.get("/shifts/active", response_model=ShiftResponse | None)
async def active_shift_endpoint(db: Db, current_user: CurrentUser):
    return await active_shift(db, current_user)


@router.get("/shifts/me", response_model=list[ShiftResponse])
async def my_shifts_endpoint(
    db: Db, current_user: CurrentUser,
    start: Annotated[date, Query()], end: Annotated[date, Query()],
):
    return await my_shifts(db, current_user, start, end)


# Pointages d'une période, pour les managers
@router.get("/shifts", response_model=list[ShiftResponse])
async def site_shifts_endpoint(
    db: Db, current_user: Manager,
    start: Annotated[date, Query()], end: Annotated[date, Query()],
    site_id: Annotated[UUID | None, Query()] = None,
):
    return await site_shifts(db, current_user, start, end, site_id)

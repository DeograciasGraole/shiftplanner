from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser, require_role
from app.models.user import User
from app.schema.shift import (
    ClockIn, ClockOut, CorrectionDecision, CorrectionResponse, ForgottenNote, HoursApproval, HoursApprovalResult,
    MissedClockIn, ShiftResponse, ShiftTimes,
)
from app.services.clock_watch import add_forgotten_note, waiting_notes
from app.services.shift_service import (
    active_shift, clock_in, clock_out, decide_correction, decide_hours, missed_clock_ins, my_shifts, pending_corrections,
    set_shift_times, site_shifts,
)

router = APIRouter()
Manager = Annotated[User, Depends(require_role("super_admin", "manager"))]
Db = Annotated[AsyncSession, Depends(get_db)]


# Arrivée : l'heure est celle du serveur, la position doit être à la maison
# Shifts arrêtés automatiquement (clock out oublié) qui attendent ma note
@router.get("/shifts/forgotten", response_model=list[ShiftResponse])
async def forgotten_endpoint(db: Db, current_user: CurrentUser):
    return await waiting_notes(db, current_user)


@router.post("/shifts/{shift_id}/forgotten-note", response_model=ShiftResponse)
async def forgotten_note_endpoint(shift_id: UUID, data: ForgottenNote, db: Db, current_user: CurrentUser):
    return await add_forgotten_note(db, shift_id, data, current_user)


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


# Corrections d'heure à approuver (arrivée ou départ), pour les managers
@router.get("/shifts/corrections", response_model=list[CorrectionResponse])
async def pending_corrections_endpoint(db: Db, current_user: Manager):
    return await pending_corrections(db, current_user)


@router.post("/shifts/{shift_id}/correction", response_model=ShiftResponse)
async def decide_correction_endpoint(shift_id: UUID, data: CorrectionDecision, db: Db, current_user: Manager):
    return await decide_correction(db, shift_id, data, current_user)


# Corriger un pointage ou terminer un clock out oublié
@router.post("/shifts/{shift_id}/times", response_model=ShiftResponse)
async def set_shift_times_endpoint(shift_id: UUID, data: ShiftTimes, db: Db, current_user: Manager):
    return await set_shift_times(db, shift_id, data, current_user)


# Approuver ou refuser des heures
@router.post("/shifts/approvals", response_model=HoursApprovalResult)
async def decide_hours_endpoint(data: HoursApproval, db: Db, current_user: Manager):
    return await decide_hours(db, data, current_user)


# Shifts commencés depuis 15 min sans clock in, pour les managers
@router.get("/shifts/missed", response_model=list[MissedClockIn])
async def missed_clock_ins_endpoint(db: Db, current_user: Manager):
    return await missed_clock_ins(db, current_user)


# Pointages d'une période, pour les managers
@router.get("/shifts", response_model=list[ShiftResponse])
async def site_shifts_endpoint(
    db: Db, current_user: Manager,
    start: Annotated[date, Query()], end: Annotated[date, Query()],
    site_id: Annotated[UUID | None, Query()] = None,
):
    return await site_shifts(db, current_user, start, end, site_id)

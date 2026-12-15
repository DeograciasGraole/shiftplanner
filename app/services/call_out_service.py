from datetime import datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.call_outs import CallOut
from app.models.schedule_history import ScheduleHistory
from app.models.user import User
from app.schema.call_out import CallOutCreate, CallOutDecision
from app.services.access import ensure_site_access, site_ids_for
from app.services.schedule_service import LOCAL_TZ
from app.services.swap_service import _busy, _check_upcoming, _conflict, _schedule

_FULL = (selectinload(CallOut.requester), selectinload(CallOut.schedule))


async def _get(db: AsyncSession, call_out_id: UUID) -> CallOut:
    query = select(CallOut).where(CallOut.id == call_out_id).options(*_FULL).execution_options(populate_existing=True)
    call_out = (await db.execute(query)).scalar_one_or_none()
    if call_out is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call out not found.")
    return call_out


async def create_call_out(db: AsyncSession, data: CallOutCreate, current_user: User) -> CallOut:
    shift = await _schedule(db, data.schedule_id)
    if shift.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only call out of your own shift.")
    _check_upcoming(shift, "Your")
    pending = await db.execute(
        select(CallOut.id).where(CallOut.schedule_id == shift.id, CallOut.status == "pending_manager").limit(1)
    )
    if pending.first() is not None:
        raise _conflict("You already called out of this shift.")
    if await _busy(db, [shift.id]):
        raise _conflict("This shift has a switch request waiting. Cancel it first.")
    call_out = CallOut(
        requester_id=current_user.id, schedule_id=shift.id, reason=data.reason,
        note=(data.note or "").strip() or None,
    )
    db.add(call_out)
    await db.commit()
    return await _get(db, call_out.id)


async def my_call_outs(db: AsyncSession, current_user: User) -> list[CallOut]:
    query = (
        select(CallOut).where(CallOut.requester_id == current_user.id)
        .options(*_FULL).order_by(CallOut.created_at.desc()).limit(100)
    )
    return list((await db.execute(query)).scalars())


async def pending_call_outs(db: AsyncSession, current_user: User) -> list[CallOut]:
    query = select(CallOut).where(CallOut.status == "pending_manager").options(*_FULL).order_by(CallOut.created_at)
    items = list((await db.execute(query)).scalars())
    allowed = await site_ids_for(db, current_user)
    return [c for c in items if allowed is None or c.schedule.site_id in allowed]


async def cancel_call_out(db: AsyncSession, call_out_id: UUID, current_user: User) -> CallOut:
    call_out = await _get(db, call_out_id)
    if call_out.requester_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the person who called out can cancel.")
    if call_out.status != "pending_manager":
        raise _conflict("This call out is already closed.")
    call_out.status = "cancelled"
    await db.commit()
    return await _get(db, call_out.id)


async def decide_call_out(db: AsyncSession, call_out_id: UUID, data: CallOutDecision, current_user: User) -> CallOut:
    call_out = await _get(db, call_out_id)
    shift = call_out.schedule
    await ensure_site_access(db, current_user, shift.site_id)
    if call_out.status != "pending_manager":
        raise _conflict("This call out isn't waiting for a manager.")
    call_out.manager_note = (data.note or "").strip() or None
    call_out.decided_by, call_out.decided_at = current_user.id, datetime.now(LOCAL_TZ)

    if not data.approve:
        call_out.status = "rejected"
        await db.commit()
        return await _get(db, call_out.id)

    if shift.user_id != call_out.requester_id:
        raise _conflict("The schedule changed since this call out.")
    if shift.end_at <= datetime.now(LOCAL_TZ):
        raise _conflict("This shift is already over.")
    # Le shift devient un open shift que les collègues de la maison peuvent prendre
    name = call_out.requester.full_name
    shift.user_id, shift.staff_name = None, None
    shift.is_open, shift.claim_status, shift.claimed_by = True, "none", None
    shift.note = f"Called out — {name} ({call_out.reason})"[:500]
    db.add(ScheduleHistory(schedule_id=shift.id, actor_id=current_user.id, action="called_out",
                           detail=f"{name} called out ({call_out.reason})"))
    call_out.status = "approved"
    await db.commit()
    return await _get(db, call_out.id)

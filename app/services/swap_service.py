# Échanges de shift : le DSP propose, le collègue accepte, le manager approuve.
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.call_outs import CallOut
from app.models.schedule_history import ScheduleHistory
from app.models.schedules import Schedule
from app.models.shift_swaps import PENDING_SWAP, ShiftSwap
from app.models.user import User
from app.schema.swap import SwapAnswer, SwapCreate, SwapDecision
from app.services.access import ensure_site_access, site_ids_for
from app.services.schedule_service import LOCAL_TZ


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def _invalid(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


def _first(name: str) -> str:
    return name.split()[0] if name.strip() else name


async def _schedule(db: AsyncSession, schedule_id: UUID) -> Schedule:
    schedule = await db.get(Schedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found.")
    return schedule


def _check_upcoming(schedule: Schedule, whose: str) -> None:
    if schedule.is_open:
        raise _invalid(f"{whose} shift is an open shift.")
    if schedule.start_at <= datetime.now(LOCAL_TZ):
        raise _conflict(f"{whose} shift has already started.")


_FULL = (
    selectinload(ShiftSwap.requester), selectinload(ShiftSwap.coworker),
    selectinload(ShiftSwap.give), selectinload(ShiftSwap.take),
)


async def _get(db: AsyncSession, swap_id: UUID) -> ShiftSwap:
    # Recharge la demande et ses shifts : après un commit, l'objet en mémoire n'a pas ses relations
    query = select(ShiftSwap).where(ShiftSwap.id == swap_id).options(*_FULL).execution_options(populate_existing=True)
    swap = (await db.execute(query)).scalar_one_or_none()
    if swap is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Swap request not found.")
    return swap


async def _busy(db: AsyncSession, schedule_ids: list[UUID]) -> bool:
    query = select(ShiftSwap.id).where(
        ShiftSwap.status.in_(PENDING_SWAP),
        or_(ShiftSwap.give_schedule_id.in_(schedule_ids), ShiftSwap.take_schedule_id.in_(schedule_ids)),
    )
    return (await db.execute(query.limit(1))).first() is not None


async def create_swap(db: AsyncSession, data: SwapCreate, current_user: User) -> ShiftSwap:
    give = await _schedule(db, data.give_schedule_id)
    if give.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only swap your own shift.")
    _check_upcoming(give, "Your")

    take = None
    if data.take_schedule_id:
        take = await _schedule(db, data.take_schedule_id)
        await ensure_site_access(db, current_user, take.site_id)
        if take.user_id is None:
            who = take.staff_name or "This coworker"
            raise _invalid(f"{who} has no Shifty account linked yet. Ask your manager.")
        if data.coworker_id and data.coworker_id != take.user_id:
            raise _invalid("That shift belongs to someone else.")
        coworker_id = take.user_id
        _check_upcoming(take, "Their")
    elif data.coworker_id:
        coworker_id = data.coworker_id
    else:
        raise _invalid("Choose a coworker or one of their shifts.")

    if coworker_id == current_user.id:
        raise _invalid("You can't swap with yourself.")
    coworker = await db.get(User, coworker_id)
    if coworker is None or coworker.status != "active":
        raise _invalid("This coworker can't receive swaps.")
    # Le collègue doit pouvoir travailler dans la maison du shift qu'il reçoit
    allowed = await site_ids_for(db, coworker)
    if allowed is not None and give.site_id not in allowed:
        raise _invalid(f"{_first(coworker.full_name)} doesn't work at that house.")

    ids = [give.id] + ([take.id] if take else [])
    if await _busy(db, ids):
        raise _conflict("There is already a swap request for this shift.")
    called_out = await db.execute(
        select(CallOut.id).where(CallOut.schedule_id == give.id, CallOut.status == "pending_manager").limit(1)
    )
    if called_out.first() is not None:
        raise _conflict("You already called out of this shift.")

    swap = ShiftSwap(
        requester_id=current_user.id, coworker_id=coworker_id,
        give_schedule_id=give.id, take_schedule_id=take.id if take else None,
        message=(data.message or "").strip() or None,
    )
    db.add(swap)
    await db.commit()
    return await _get(db, swap.id)


async def my_swaps(db: AsyncSession, current_user: User) -> list[ShiftSwap]:
    query = (
        select(ShiftSwap)
        .where(or_(ShiftSwap.requester_id == current_user.id, ShiftSwap.coworker_id == current_user.id))
        .options(*_FULL)
        .order_by(ShiftSwap.created_at.desc())
        .limit(100)
    )
    return list((await db.execute(query)).scalars())


async def pending_for_manager(db: AsyncSession, current_user: User) -> list[ShiftSwap]:
    query = select(ShiftSwap).where(ShiftSwap.status == "pending_manager").options(*_FULL).order_by(ShiftSwap.coworker_answered_at)
    swaps = list((await db.execute(query)).scalars())
    allowed = await site_ids_for(db, current_user)
    return [s for s in swaps if allowed is None or s.give.site_id in allowed]


async def answer_swap(db: AsyncSession, swap_id: UUID, data: SwapAnswer, current_user: User) -> ShiftSwap:
    swap = await _get(db, swap_id)
    if swap.coworker_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This request isn't for you.")
    if swap.status != "pending_coworker":
        raise _conflict("This request was already answered.")
    swap.status = "pending_manager" if data.accept else "declined"
    swap.coworker_answered_at = datetime.now(LOCAL_TZ)
    await db.commit()
    return await _get(db, swap.id)


async def cancel_swap(db: AsyncSession, swap_id: UUID, current_user: User) -> ShiftSwap:
    swap = await _get(db, swap_id)
    if swap.requester_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the person who asked can cancel.")
    if swap.status not in PENDING_SWAP:
        raise _conflict("This request is already closed.")
    swap.status = "cancelled"
    await db.commit()
    return await _get(db, swap.id)


async def decide_swap(db: AsyncSession, swap_id: UUID, data: SwapDecision, current_user: User) -> ShiftSwap:
    swap = await _get(db, swap_id)
    await ensure_site_access(db, current_user, swap.give.site_id)
    if swap.status != "pending_manager":
        raise _conflict("This request isn't waiting for a manager.")
    swap.manager_note = (data.note or "").strip() or None
    swap.decided_by, swap.decided_at = current_user.id, datetime.now(LOCAL_TZ)

    if not data.approve:
        swap.status = "rejected"
        await db.commit()
        return await _get(db, swap.id)

    give, take = swap.give, swap.take
    # Le planning a pu changer depuis la demande
    if give.user_id != swap.requester_id or (take is not None and take.user_id != swap.coworker_id):
        raise _conflict("The schedule changed since this request. Ask them to send a new one.")
    for s in (give, take):
        if s is not None and s.start_at <= datetime.now(LOCAL_TZ):
            raise _conflict("One of these shifts has already started.")

    requester, coworker = swap.requester, swap.coworker
    give.user_id, give.staff_name = coworker.id, coworker.full_name
    db.add(ScheduleHistory(schedule_id=give.id, actor_id=current_user.id, action="swapped",
                           detail=f"{requester.full_name} → {coworker.full_name}"))
    if take is not None:
        take.user_id, take.staff_name = requester.id, requester.full_name
        db.add(ScheduleHistory(schedule_id=take.id, actor_id=current_user.id, action="swapped",
                               detail=f"{coworker.full_name} → {requester.full_name}"))
    swap.status = "approved"
    await db.commit()
    return await _get(db, swap.id)

"""Clock out oublié.

15 min après la fin du shift, le DSP reçoit un rappel. À 30 min, son temps s'arrête à l'heure
de fin du shift : il ne compte pas les minutes d'oubli. Il écrit ensuite sa note dans l'app et,
s'il est vraiment parti plus tard, demande la correction que le manager approuve.
Un shift hors planning n'a pas d'heure de fin : on prend 12 h après l'arrivée.
"""
import asyncio
import logging
from datetime import datetime, timedelta
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.schedules import Schedule
from app.models.shifts import Shift
from app.models.sites import Site
from app.models.user import User
from app.schema.shift import ForgottenNote
from app.services.access import MANAGER_ROLES
from app.services.push_service import send_push
from app.services.schedule_service import LOCAL_TZ
from app.services.shift_service import now_utc, paid_hours

REMIND_AFTER = timedelta(minutes=15)
STOP_AFTER = timedelta(minutes=30)
UNSCHEDULED_LENGTH = timedelta(hours=12)
EVERY_SECONDS = 60
NOTE_DAYS = 14  # au-delà, le manager s'en occupe

logger = logging.getLogger(__name__)


def expected_end(shift: Shift, schedule: Schedule | None) -> datetime:
    """Fin prévue : celle du planning, ou 12 h après l'arrivée pour un shift hors planning."""
    if schedule is not None and schedule.end_at > shift.clock_in_at:
        return schedule.end_at
    return shift.clock_in_at + UNSCHEDULED_LENGTH


def _clock(value: datetime) -> str:
    local = value.astimezone(LOCAL_TZ)
    return f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


async def check_forgotten(db: AsyncSession, now: datetime | None = None) -> tuple[int, int]:
    """Envoie les rappels et arrête les shifts oubliés. Renvoie (rappels, arrêts)."""
    now = now or now_utc()
    rows = (
        await db.execute(
            select(Shift, Schedule, Site.name, User.full_name)
            .join(Site, Site.id == Shift.site_id)
            .join(User, User.id == Shift.user_id)
            .outerjoin(Schedule, Schedule.id == Shift.schedule_id)
            .where(Shift.status == "active")
        )
    ).all()
    reminders: list[tuple[UUID, str]] = []
    stopped: list[tuple[Shift, str, str]] = []
    for shift, schedule, site_name, name in rows:
        end = expected_end(shift, schedule)
        if now >= end + STOP_AFTER:
            shift.clock_out_at = end
            shift.status = "completed"
            shift.auto_stopped = True
            shift.hours_worked = paid_hours(shift)
            stopped.append((shift, site_name, name))
        elif now >= end + REMIND_AFTER and shift.reminded_at is None:
            shift.reminded_at = now
            reminders.append((shift.user_id, _clock(end)))
    if not reminders and not stopped:
        return 0, 0
    await db.commit()

    for user_id, end in reminders:
        await send_push(
            [user_id], title="Still at work?",
            body=f"Your shift ended at {end}. Clock out now, or your time stops in 15 minutes.",
            group="clock", channel="shifts",
        )
    if stopped:
        managers = list(
            (await db.execute(select(User.id).where(User.role.in_(MANAGER_ROLES), User.status == "active"))).scalars()
        )
        for shift, site_name, name in stopped:
            end = _clock(shift.clock_out_at)
            await send_push(
                [shift.user_id], title="You forgot to clock out",
                body=f"We stopped your time at {end}. Open Shifty to add your note.",
                group="clock", channel="shifts",
            )
            await send_push(
                [m for m in managers if m != shift.user_id], title=f"{site_name} · Clock out forgotten",
                body=f"{name}'s time was stopped at {end}.", group="clock", channel="shifts",
            )
    return len(reminders), len(stopped)


async def watch_forever() -> None:
    """Tourne avec l'API : une vérification par minute."""
    while True:
        try:
            async with AsyncSessionLocal() as db:
                await check_forgotten(db)
        except Exception:  # une erreur ne doit pas arrêter la surveillance
            logger.exception("Forgotten clock-out check failed")
        await asyncio.sleep(EVERY_SECONDS)


async def waiting_notes(db: AsyncSession, current_user: User) -> list[Shift]:
    """Mes shifts arrêtés automatiquement qui attendent encore ma note."""
    query = (
        select(Shift)
        .where(
            Shift.user_id == current_user.id, Shift.auto_stopped.is_(True), Shift.note.is_(None),
            Shift.clock_in_at >= now_utc() - timedelta(days=NOTE_DAYS),
        )
        .order_by(Shift.clock_in_at)
    )
    return list((await db.execute(query)).scalars())


async def add_forgotten_note(db: AsyncSession, shift_id: UUID, data: ForgottenNote, current_user: User) -> Shift:
    shift = await db.get(Shift, shift_id)
    if shift is None or shift.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found.")
    if not shift.auto_stopped or shift.note is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This shift already has its note.")
    note = data.note.strip()
    if not note:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Write your daily note.")
    if data.adjustment:
        requested = data.adjustment.requested_clock_out_at
        if requested.tzinfo is None:
            requested = requested.replace(tzinfo=LOCAL_TZ)
        start = shift.requested_clock_in_at if shift.adjust_status in ("pending", "approved") and shift.requested_clock_in_at else shift.clock_in_at
        if requested >= now_utc():
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Choose a time before now.")
        if requested <= start:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The departure time must be after your arrival.")
        if requested - start > timedelta(hours=24):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="A shift can't be longer than 24 hours.")
        shift.requested_clock_out_at = requested
        shift.out_adjust_reason = data.adjustment.reason.strip()
        shift.out_adjust_status = "pending"
    shift.note = note
    await db.commit()
    await db.refresh(shift)
    return shift

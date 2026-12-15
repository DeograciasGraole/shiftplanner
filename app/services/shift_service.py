import math
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.schedules import Schedule
from app.models.shifts import Shift
from app.models.sites import Site
from app.models.user import User
from app.schema.shift import ClockIn, ClockOut
from app.services.access import ensure_site_access
from app.services.schedule_service import LOCAL_TZ, MAX_RANGE_DAYS

# Un shift ne dépasse pas 24 h : au-delà, c'est un oubli de clock out que le manager corrige
MAX_SHIFT = timedelta(hours=24)
MAX_ADJUSTMENT = timedelta(hours=1)
# Un shift du planning est rattaché au pointage s'il commence à moins de 3 h de l'arrivée
SCHEDULE_WINDOW = timedelta(hours=3)


def now_utc() -> datetime:
    return datetime.now(UTC)


def distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Distance à vol d'oiseau entre deux points GPS, en mètres."""
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def check_location(site: Site, lat: float | None, lng: float | None) -> None:
    """Pointage seulement sur place, si la maison a ses coordonnées GPS."""
    if site.latitude is None or site.longitude is None:
        return
    if lat is None or lng is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Your location is needed to clock in or out.")
    meters = distance_m(lat, lng, site.latitude, site.longitude)
    if meters > site.clock_radius_m:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"You are {round(meters)} m from {site.name}. Clock in and out at the house.",
        )


async def active_shift(db: AsyncSession, current_user: User) -> Shift | None:
    query = select(Shift).where(Shift.user_id == current_user.id, Shift.status == "active")
    return (await db.execute(query)).scalar_one_or_none()


async def _resolve_site_and_schedule(db: AsyncSession, data: ClockIn, current_user: User, at: datetime) -> tuple[Site, Schedule | None]:
    schedule = None
    if data.schedule_id:
        schedule = await db.get(Schedule, data.schedule_id)
        if schedule is None or schedule.user_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This shift is not on your schedule.")
        site_id = schedule.site_id
    else:
        site_id = data.site_id or current_user.site_id
        if site_id is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Choose the house you are working at.")
        # Le shift prévu le plus proche de l'heure d'arrivée, s'il y en a un
        query = (
            select(Schedule)
            .where(
                Schedule.user_id == current_user.id, Schedule.site_id == site_id,
                Schedule.start_at >= at - SCHEDULE_WINDOW, Schedule.start_at <= at + SCHEDULE_WINDOW,
            )
        )
        candidates = list((await db.execute(query)).scalars())
        schedule = min(candidates, key=lambda s: abs(s.start_at - at), default=None)

    await ensure_site_access(db, current_user, site_id)
    site = await db.get(Site, site_id)
    if site is None or not site.active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site not found.")
    return site, schedule


async def clock_in(db: AsyncSession, data: ClockIn, current_user: User) -> Shift:
    if await active_shift(db, current_user):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You are already clocked in.")
    at = now_utc()
    site, schedule = await _resolve_site_and_schedule(db, data, current_user, at)
    check_location(site, data.latitude, data.longitude)

    shift = Shift(
        user_id=current_user.id, site_id=site.id, schedule_id=schedule.id if schedule else None,
        clock_in_at=at, clock_in_lat=data.latitude, clock_in_lng=data.longitude,
        status="active", approval_status="pending",
    )
    if data.adjustment:
        requested = data.adjustment.requested_clock_in_at
        if requested.tzinfo is None:
            requested = requested.replace(tzinfo=LOCAL_TZ)
        if abs(requested - at) > MAX_ADJUSTMENT:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The arrival time can move by one hour at most.")
        shift.requested_clock_in_at = requested
        shift.adjust_reason = data.adjustment.reason.strip()
        shift.adjust_coworker = (data.adjustment.coworker or "").strip() or None
        shift.adjust_status = "pending"

    db.add(shift)
    try:
        await db.commit()
    except IntegrityError:
        # Deux clock in envoyés en même temps : l'index unique n'en garde qu'un
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You are already clocked in.")
    await db.refresh(shift)
    return shift


async def clock_out(db: AsyncSession, shift_id: UUID, data: ClockOut, current_user: User) -> Shift:
    shift = await db.get(Shift, shift_id)
    if shift is None or shift.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found.")
    if shift.status != "active":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This shift is already clocked out.")
    note = data.note.strip()
    if not note:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Write your daily note to clock out.")

    at = now_utc()
    if at - shift.clock_in_at > MAX_SHIFT:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="This shift is over 24 hours. Tell your manager your real clock-out time.",
        )
    site = await db.get(Site, shift.site_id)
    check_location(site, data.latitude, data.longitude)

    shift.clock_out_at = at
    shift.clock_out_lat, shift.clock_out_lng = data.latitude, data.longitude
    shift.hours_worked = Decimal(str(round((at - shift.clock_in_at).total_seconds() / 3600, 2)))
    shift.note = note
    shift.status = "completed"
    await db.commit()
    await db.refresh(shift)
    return shift


async def my_shifts(db: AsyncSession, current_user: User, start: date, end: date) -> list[Shift]:
    if end < start or (end - start).days > MAX_RANGE_DAYS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Choose at most {MAX_RANGE_DAYS} days, end after start.")
    start_at = datetime.combine(start, datetime.min.time(), LOCAL_TZ)
    end_at = datetime.combine(end + timedelta(days=1), datetime.min.time(), LOCAL_TZ)
    query = (
        select(Shift)
        .where(Shift.user_id == current_user.id, Shift.clock_in_at >= start_at, Shift.clock_in_at < end_at)
        .order_by(Shift.clock_in_at.desc())
    )
    return list((await db.execute(query)).scalars())


async def site_shifts(db: AsyncSession, current_user: User, start: date, end: date, site_id: UUID | None) -> list[Shift]:
    """Pointages pour le manager (approbations, timesheets)."""
    if end < start or (end - start).days > MAX_RANGE_DAYS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Choose at most {MAX_RANGE_DAYS} days, end after start.")
    start_at = datetime.combine(start, datetime.min.time(), LOCAL_TZ)
    end_at = datetime.combine(end + timedelta(days=1), datetime.min.time(), LOCAL_TZ)
    query = select(Shift).where(Shift.clock_in_at >= start_at, Shift.clock_in_at < end_at)
    if site_id:
        query = query.where(Shift.site_id == site_id)
    return list((await db.execute(query.order_by(Shift.clock_in_at))).scalars())

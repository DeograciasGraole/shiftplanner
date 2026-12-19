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
from app.schema.shift import ClockIn, ClockOut, CorrectionDecision, HoursApproval, HoursApprovalResult, ShiftResponse, ShiftTimes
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
        # On ne pointe pas un shift qui commence dans plus de 3 h, ni un shift fini
        if schedule.start_at - at > SCHEDULE_WINDOW:
            opens = (schedule.start_at - SCHEDULE_WINDOW).astimezone(LOCAL_TZ)
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Clock in opens at {opens.strftime('%I:%M %p').lstrip('0')}.",
            )
        if schedule.end_at <= at:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="This shift is already over.")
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
        # On corrige seulement vers plus tôt, jamais avant le début prévu du shift
        if requested >= at:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Choose a time before now.")
        if schedule is not None and requested < schedule.start_at:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The arrival time can't be before the start of your shift.",
            )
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

    if data.adjustment:
        requested = data.adjustment.requested_clock_out_at
        if requested.tzinfo is None:
            requested = requested.replace(tzinfo=LOCAL_TZ)
        start = shift.requested_clock_in_at if shift.adjust_status == "pending" and shift.requested_clock_in_at else shift.clock_in_at
        if requested >= at:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Choose a time before now.")
        if requested <= start:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The departure time must be after your arrival.")
        shift.requested_clock_out_at = requested
        shift.out_adjust_reason = data.adjustment.reason.strip()
        shift.out_adjust_status = "pending"

    shift.clock_out_at = at
    shift.clock_out_lat, shift.clock_out_lng = data.latitude, data.longitude
    shift.note = note
    shift.status = "completed"
    shift.hours_worked = paid_hours(shift)
    await db.commit()
    await db.refresh(shift)
    return shift


def paid_hours(shift: Shift) -> Decimal | None:
    """Heures payées : les heures corrigées seulement si le manager les a approuvées."""
    if shift.clock_out_at is None:
        return None
    start = shift.requested_clock_in_at if shift.adjust_status == "approved" and shift.requested_clock_in_at else shift.clock_in_at
    end = shift.requested_clock_out_at if shift.out_adjust_status == "approved" and shift.requested_clock_out_at else shift.clock_out_at
    hours = max(0.0, (end - start).total_seconds() / 3600)
    return Decimal(str(round(min(hours, 24.0), 2)))


async def _correction_rows(db: AsyncSession, shifts: list[Shift]) -> list[dict]:
    users = {u.id: u for u in (await db.execute(select(User).where(User.id.in_({s.user_id for s in shifts})))).scalars()} if shifts else {}
    sites = {s.id: s for s in (await db.execute(select(Site).where(Site.id.in_({s.site_id for s in shifts})))).scalars()} if shifts else {}
    sched_ids = {s.schedule_id for s in shifts if s.schedule_id}
    scheds = {s.id: s for s in (await db.execute(select(Schedule).where(Schedule.id.in_(sched_ids)))).scalars()} if sched_ids else {}
    rows = []
    for s in shifts:
        data = ShiftResponse.model_validate(s).model_dump()
        user, site, sched = users.get(s.user_id), sites.get(s.site_id), scheds.get(s.schedule_id)
        data.update(
            staff_name=(user.full_name if user else "Unknown") or "Unknown",
            site_name=site.name if site else "",
            scheduled_start_at=sched.start_at if sched else None,
            scheduled_end_at=sched.end_at if sched else None,
        )
        rows.append(data)
    return rows


async def pending_corrections(db: AsyncSession, current_user: User) -> list[dict]:
    """Corrections d'heure à approuver, pour le manager."""
    query = (
        select(Shift)
        .where((Shift.adjust_status == "pending") | (Shift.out_adjust_status == "pending"))
        .where(Shift.user_id != current_user.id)
        .order_by(Shift.clock_in_at)
    )
    return await _correction_rows(db, list((await db.execute(query)).scalars()))


async def decide_correction(db: AsyncSession, shift_id: UUID, data: CorrectionDecision, current_user: User) -> Shift:
    shift = await db.get(Shift, shift_id)
    if shift is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found.")
    if shift.user_id == current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Another manager must approve your own time.")
    if shift.adjust_status != "pending" and shift.out_adjust_status != "pending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="There is no time correction to answer.")
    if not data.approve and not (data.note or "").strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Give a reason to refuse.")
    decision = "approved" if data.approve else "rejected"
    if shift.adjust_status == "pending":
        shift.adjust_status = decision
    if shift.out_adjust_status == "pending":
        shift.out_adjust_status = decision
    shift.adjust_manager_note = (data.note or "").strip() or None
    shift.hours_worked = paid_hours(shift)
    await db.commit()
    await db.refresh(shift)
    return shift


def _local(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=LOCAL_TZ)


async def set_shift_times(db: AsyncSession, shift_id: UUID, data: ShiftTimes, current_user: User) -> Shift:
    """Corrige un pointage, ou termine le shift d'un employé qui a oublié son clock out.
    Les heures pointées au départ restent enregistrées ; les nouvelles sont celles qui sont payées."""
    shift = await db.get(Shift, shift_id)
    if shift is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found.")
    if shift.user_id == current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Another manager must change your own hours.")
    start = shift.requested_clock_in_at if shift.adjust_status == "approved" and shift.requested_clock_in_at else shift.clock_in_at
    end = shift.requested_clock_out_at if shift.out_adjust_status == "approved" and shift.requested_clock_out_at else shift.clock_out_at
    if data.clock_in_at:
        start = _local(data.clock_in_at)
    if data.clock_out_at:
        end = _local(data.clock_out_at)
    if max(start, end or start) > now_utc():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Choose a time before now.")
    if end is not None:
        if end <= start:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="The departure time must be after the arrival.")
        if end - start > MAX_SHIFT:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="A shift can't be longer than 24 hours.")

    reason = data.reason.strip()
    if data.clock_in_at:
        shift.requested_clock_in_at, shift.adjust_status, shift.adjust_reason = start, "approved", reason
    if data.clock_out_at:
        shift.out_adjust_status, shift.out_adjust_reason = "approved", reason
        if shift.clock_out_at is None:
            # Parti avant l'heure pointée à l'arrivée : l'arrivée corrigée devient la seule valable
            if end <= shift.clock_in_at:
                shift.clock_in_at = start
            shift.clock_out_at, shift.status = end, "completed"
        else:
            shift.requested_clock_out_at = end
    shift.adjust_manager_note = f"Hours set by {current_user.full_name}"[:300]
    shift.hours_worked = paid_hours(shift)
    await db.commit()
    await db.refresh(shift)
    return shift


async def decide_hours(db: AsyncSession, data: HoursApproval, current_user: User) -> HoursApprovalResult:
    """Approuve ou refuse des heures. Des heures refusées ne sont pas payées."""
    shifts = list((await db.execute(select(Shift).where(Shift.id.in_(data.shift_ids)))).scalars())
    updated = 0
    for shift in shifts:
        waiting = "pending" in (shift.adjust_status, shift.out_adjust_status)
        if shift.status != "completed" or shift.user_id == current_user.id or (data.approve and waiting):
            continue
        shift.approval_status = "approved" if data.approve else "rejected"
        updated += 1
    await db.commit()
    return HoursApprovalResult(updated=updated, skipped=len(set(data.shift_ids)) - updated)


LATE_ALERT = timedelta(minutes=15)


async def missed_clock_ins(db: AsyncSession, current_user: User) -> list[dict]:
    """Shifts commencés depuis 15 min ou plus, sans clock in : pour le manager."""
    now = now_utc()
    query = select(Schedule).where(
        Schedule.user_id.is_not(None), Schedule.is_open.is_(False),
        Schedule.start_at <= now - LATE_ALERT, Schedule.end_at > now,
    )
    schedules = list((await db.execute(query)).scalars())
    if not schedules:
        return []
    user_ids = {s.user_id for s in schedules}
    # Un pointage qui commence dans la fenêtre du shift compte comme un clock in
    recent = list((await db.execute(
        select(Shift).where(Shift.user_id.in_(user_ids), Shift.clock_in_at >= now - MAX_SHIFT)
    )).scalars())
    users = {u.id: u for u in (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars()}
    sites = {s.id: s for s in (await db.execute(select(Site).where(Site.id.in_({s.site_id for s in schedules})))).scalars()}
    rows = []
    for s in sorted(schedules, key=lambda x: x.start_at):
        clocked = any(
            sh.user_id == s.user_id and (sh.schedule_id == s.id or s.start_at - SCHEDULE_WINDOW <= sh.clock_in_at < s.end_at)
            for sh in recent
        )
        if clocked:
            continue
        user, site = users.get(s.user_id), sites.get(s.site_id)
        rows.append(dict(
            schedule_id=s.id, site_id=s.site_id, site_name=site.name if site else "",
            user_id=s.user_id, staff_name=(user.full_name if user else s.staff_name) or s.staff_name or "Unknown",
            shift_type=s.shift_type, start_at=s.start_at, end_at=s.end_at,
            minutes_late=int((now - s.start_at).total_seconds() // 60),
        ))
    return rows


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

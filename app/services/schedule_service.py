from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.schedule_history import ScheduleHistory
from app.models.schedules import Schedule
from app.models.sites import Site
from app.models.user import User
from app.models.userSites import UserSite
from app.schema.schedule import ClaimDecision, ImportResult, ImportSheetResult, ScheduleCreate, ScheduleUpdate, WeekCopy, WeekCopyResult
from app.services.access import ensure_site_access, is_manager, site_ids_for
from app.services.schedule_import import parse_schedule_workbook

# Les maisons sont dans le New Hampshire : les heures du planning sont en heure locale
LOCAL_TZ = ZoneInfo("America/New_York")
MAX_RANGE_DAYS = 62

# Horaires par défaut de chaque type de shift
DEFAULT_TIMES = {
    "day": (time(7), time(15)),
    "evening": (time(15), time(23)),
    "overnight": (time(23), time(7)),
    "float": (time(7), time(15)),
    "shadow": (time(7), time(15)),
}


def shift_window(day: date, shift_type: str, start: time | None = None, end: time | None = None) -> tuple[datetime, datetime]:
    """Début et fin du shift ; un shift qui finit à l'heure du début ou avant finit le lendemain."""
    d_start, d_end = DEFAULT_TIMES[shift_type]
    start, end = start or d_start, end or d_end
    start_at = datetime.combine(day, start, LOCAL_TZ)
    end_at = datetime.combine(day, end, LOCAL_TZ)
    if end_at <= start_at:
        end_at += timedelta(days=1)
    return start_at, end_at


def _check_range(start: date, end: date) -> None:
    if end < start:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="end must be on or after start.")
    if (end - start).days > MAX_RANGE_DAYS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"At most {MAX_RANGE_DAYS} days at a time.")


async def _log(db: AsyncSession, schedule_id: UUID, actor: User | None, action: str, detail: str | None = None) -> None:
    db.add(ScheduleHistory(schedule_id=schedule_id, actor_id=actor.id if actor else None, action=action, detail=detail))


async def _get_or_404(db: AsyncSession, schedule_id: UUID) -> Schedule:
    schedule = await db.get(Schedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found.")
    return schedule


async def _employee_or_404(db: AsyncSession, employee_id: str) -> User:
    user = (await db.execute(select(User).where(User.employee_id == employee_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    return user


async def list_schedules(
    db: AsyncSession, current_user: User, start: date, end: date, site_id: UUID | None = None, pending_claims: bool = False,
) -> list[Schedule]:
    _check_range(start, end)
    query = select(Schedule).where(and_(Schedule.date >= start, Schedule.date <= end))
    if pending_claims:
        query = query.where(Schedule.claim_status == "pending")
    if site_id:
        await ensure_site_access(db, current_user, site_id)
        query = query.where(Schedule.site_id == site_id)
    else:
        allowed = await site_ids_for(db, current_user)
        if allowed is not None:
            if not allowed:
                return []
            query = query.where(Schedule.site_id.in_(allowed))
    query = query.order_by(Schedule.date, Schedule.start_at, Schedule.staff_name)
    return list((await db.execute(query)).scalars())


async def my_schedules(db: AsyncSession, current_user: User, start: date, end: date) -> list[Schedule]:
    _check_range(start, end)
    query = (
        select(Schedule)
        .where(Schedule.user_id == current_user.id, Schedule.date >= start, Schedule.date <= end)
        .order_by(Schedule.start_at)
    )
    return list((await db.execute(query)).scalars())


async def _refuse_overlap(db: AsyncSession, user_id: UUID | None, start_at: datetime, end_at: datetime, ignore: UUID | None = None) -> None:
    """Prévient quand la personne travaille déjà à ces heures, dans n'importe quelle maison."""
    if user_id is None:
        return
    query = select(Schedule, Site.name).join(Site, Site.id == Schedule.site_id).where(
        Schedule.user_id == user_id, Schedule.start_at < end_at, Schedule.end_at > start_at, Schedule.id != ignore,
    ).order_by(Schedule.start_at).limit(1)
    if row := (await db.execute(query)).first():
        other, site_name = row
        a, b = (t.astimezone(LOCAL_TZ).strftime("%I:%M %p").lstrip("0") for t in (other.start_at, other.end_at))
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{other.staff_name} already works {a} – {b} at {site_name} on {other.date:%b} {other.date.day}.",
        )


async def create_schedule(db: AsyncSession, data: ScheduleCreate, current_user: User) -> Schedule:
    if await db.get(Site, data.site_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site not found.")
    start_at, end_at = shift_window(data.date, data.shift_type, data.start_time, data.end_time)
    user = await _employee_or_404(db, data.employee_id) if data.employee_id else None
    if user and not data.allow_overlap:
        await _refuse_overlap(db, user.id, start_at, end_at)
    schedule = Schedule(
        site_id=data.site_id, date=data.date, shift_type=data.shift_type,
        start_at=start_at, end_at=end_at,
        user_id=user.id if user else None,
        staff_name=(user.full_name if user else data.staff_name),
        individual=data.individual, note=data.note, is_open=data.is_open, source="manual",
    )
    db.add(schedule)
    await db.flush()
    await _log(db, schedule.id, current_user, "created")
    await db.commit()
    await db.refresh(schedule)
    return schedule


async def update_schedule(db: AsyncSession, schedule_id: UUID, data: ScheduleUpdate, current_user: User) -> Schedule:
    schedule = await _get_or_404(db, schedule_id)
    changes = data.model_dump(exclude_unset=True)
    details = []
    before = (schedule.user_id, schedule.start_at, schedule.end_at)

    if "employee_id" in changes:
        if changes["employee_id"]:
            user = await _employee_or_404(db, changes["employee_id"])
            schedule.user_id, schedule.staff_name = user.id, user.full_name
        else:
            schedule.user_id = None
        details.append(f"staff → {schedule.staff_name or '—'}")
    if "staff_name" in changes and "employee_id" not in changes:
        schedule.staff_name, schedule.user_id = changes["staff_name"], None
        details.append(f"staff → {schedule.staff_name or '—'}")
    if changes.get("is_open") is True and not schedule.is_open:
        schedule.is_open, schedule.user_id, schedule.staff_name = True, None, None
        schedule.claim_status, schedule.claimed_by = "none", None
        details.append("opened")
    elif changes.get("is_open") is False:
        # Donné à quelqu'un d'autre : la demande en attente est refusée
        if schedule.claim_status == "pending":
            schedule.claim_status = "approved" if schedule.user_id == schedule.claimed_by else "rejected"
        schedule.is_open = False
    for key in ("individual", "note"):
        if key in changes:
            setattr(schedule, key, changes[key])
    if changes.get("site_id") and changes["site_id"] != schedule.site_id:
        site = await db.get(Site, changes["site_id"])
        if site is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site not found.")
        schedule.site_id = site.id
        details.append(f"house → {site.name}")
    if changes.get("date") and changes["date"] != schedule.date:
        details.append(f"day → {changes['date']:%b} {changes['date'].day}")
    if {"date", "shift_type", "start_time", "end_time"} & changes.keys():
        kind = changes.get("shift_type") or schedule.shift_type
        # Même type de shift : les heures non envoyées ne changent pas
        start, end = (
            (schedule.start_at.astimezone(LOCAL_TZ).time(), schedule.end_at.astimezone(LOCAL_TZ).time())
            if kind == schedule.shift_type else (None, None)
        )
        schedule.date, schedule.shift_type = changes.get("date") or schedule.date, kind
        schedule.start_at, schedule.end_at = shift_window(
            schedule.date, kind, changes.get("start_time") or start, changes.get("end_time") or end
        )
        if {"shift_type", "start_time", "end_time"} & changes.keys():
            a, b = (t.astimezone(LOCAL_TZ).strftime("%I:%M %p").lstrip("0") for t in (schedule.start_at, schedule.end_at))
            details.append(f"time → {a} – {b}")
    if not data.allow_overlap and before != (schedule.user_id, schedule.start_at, schedule.end_at):
        with db.no_autoflush:
            await _refuse_overlap(db, schedule.user_id, schedule.start_at, schedule.end_at, schedule.id)

    await _log(db, schedule.id, current_user, "updated", ", ".join(details) or None)
    await db.commit()
    await db.refresh(schedule)
    return schedule


async def delete_schedule(db: AsyncSession, schedule_id: UUID) -> None:
    schedule = await _get_or_404(db, schedule_id)
    await db.delete(schedule)
    await db.commit()


async def copy_week(db: AsyncSession, data: WeekCopy) -> WeekCopyResult:
    """Copie une semaine de planning. Une maison qui a déjà des shifts dans la semaine d'arrivée est laissée telle quelle."""
    def week_of(monday: date):
        query = select(Schedule).where(Schedule.date >= monday, Schedule.date <= monday + timedelta(days=6))
        return query.where(Schedule.site_id == data.site_id) if data.site_id else query

    source = list((await db.execute(week_of(data.from_monday))).scalars())
    if not source:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="There is no shift to copy in this week.")
    filled = {s.site_id for s in (await db.execute(week_of(data.to_monday))).scalars()}
    off = set((await db.execute(select(User.id).where(User.status == "inactive"))).scalars())
    shift_by = data.to_monday - data.from_monday
    copied = 0
    for s in source:
        if s.site_id in filled:
            continue
        day = s.date + shift_by
        start_at, end_at = shift_window(
            day, s.shift_type, s.start_at.astimezone(LOCAL_TZ).time(), s.end_at.astimezone(LOCAL_TZ).time()
        )
        # Compte désactivé : personne ne viendrait, le shift est donc ouvert
        is_open = s.is_open or s.user_id in off
        db.add(Schedule(
            site_id=s.site_id, date=day, shift_type=s.shift_type, start_at=start_at, end_at=end_at,
            user_id=None if is_open else s.user_id, staff_name=None if is_open else s.staff_name,
            individual=s.individual, is_open=is_open, source="manual",
        ))
        copied += 1
    skipped = filled & {s.site_id for s in source}
    names = list((await db.execute(select(Site.name).where(Site.id.in_(skipped)).order_by(Site.name))).scalars()) if skipped else []
    await db.commit()
    return WeekCopyResult(copied=copied, skipped_sites=names)


async def claim_schedule(db: AsyncSession, schedule_id: UUID, current_user: User) -> Schedule:
    """Un DSP demande un open shift de sa maison ; le manager valide ensuite."""
    schedule = await _get_or_404(db, schedule_id)
    await ensure_site_access(db, current_user, schedule.site_id)
    if not schedule.is_open:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This shift is not open.")
    if schedule.claim_status == "pending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Someone already asked for this shift.")
    if schedule.end_at <= datetime.now(LOCAL_TZ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This shift is over.")
    schedule.claim_status, schedule.claimed_by = "pending", current_user.id
    await _log(db, schedule.id, current_user, "claimed")
    await db.commit()
    await db.refresh(schedule)
    return schedule


async def cancel_claim(db: AsyncSession, schedule_id: UUID, current_user: User) -> Schedule:
    schedule = await _get_or_404(db, schedule_id)
    if schedule.claim_status != "pending" or schedule.claimed_by != current_user.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You have no pending request for this shift.")
    schedule.claim_status, schedule.claimed_by = "none", None
    await _log(db, schedule.id, current_user, "claim_cancelled")
    await db.commit()
    await db.refresh(schedule)
    return schedule


async def decide_claim(db: AsyncSession, schedule_id: UUID, data: ClaimDecision, current_user: User) -> Schedule:
    schedule = await _get_or_404(db, schedule_id)
    if schedule.claim_status != "pending" or schedule.claimed_by is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No pending request for this shift.")
    claimer = await db.get(User, schedule.claimed_by)
    if data.approve:
        schedule.user_id, schedule.staff_name = claimer.id, claimer.full_name
        schedule.is_open, schedule.claim_status = False, "approved"
        await _log(db, schedule.id, current_user, "claim_approved", claimer.full_name)
    else:
        schedule.claim_status = "rejected"
        await _log(db, schedule.id, current_user, "claim_rejected", claimer.full_name)
    await db.commit()
    await db.refresh(schedule)
    return schedule


async def schedule_history(db: AsyncSession, schedule_id: UUID, current_user: User) -> list[ScheduleHistory]:
    schedule = await _get_or_404(db, schedule_id)
    await ensure_site_access(db, current_user, schedule.site_id)
    query = select(ScheduleHistory).where(ScheduleHistory.schedule_id == schedule_id).order_by(ScheduleHistory.created_at)
    return list((await db.execute(query)).scalars())


def _name_key(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


async def import_workbook(db: AsyncSession, data: bytes, current_user: User, from_date: date | None = None, preview: bool = False) -> ImportResult:
    """Remplace le planning importé de chaque maison par celui du classeur.
    Les shifts ajoutés à la main (source « manual ») ne sont pas touchés.
    En aperçu, tout est calculé de la même façon puis annulé."""
    try:
        parsed = parse_schedule_workbook(data, from_date)
    except Exception:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="This file is not a readable Excel schedule.")

    sites = list((await db.execute(select(Site))).scalars())
    users = list((await db.execute(select(User))).scalars())
    extra = {(x.user_id, x.site_id) for x in (await db.execute(select(UserSite))).scalars()}
    warnings = list(parsed.warnings)
    results: list[ImportSheetResult] = []
    imported = 0

    for sheet in parsed.sheets:
        site = next((s for s in sites if sheet["site_key"] in s.name.lower()), None)
        rows = [p for p in parsed.shifts if p.sheet == sheet["sheet"]]
        if site is None:
            warnings.append(f"{sheet['sheet']}: no site named like « {sheet['site_key']} » — create it first")
            results.append(ImportSheetResult(
                sheet=sheet["sheet"], site_id=None, site_name=None, weeks=sheet["weeks"], shifts=0,
                linked_to_accounts=0, replaced=0, date_from=None, date_to=None,
            ))
            continue
        if not rows:
            continue

        # Comptes de la maison, reconnus par leur nom complet ou leur prénom (s'il est unique)
        staff = [u for u in users if u.site_id == site.id or (u.id, site.id) in extra]
        by_full = {_name_key(u.full_name): u for u in staff}
        first_names: dict[str, list[User]] = {}
        for u in staff:
            first_names.setdefault(_name_key(u.full_name.split()[0]), []).append(u)

        def match(name: str) -> User | None:
            if not name:
                return None
            if (u := by_full.get(_name_key(name))):
                return u
            same = first_names.get(_name_key(name.split()[0]), [])
            return same[0] if len(same) == 1 else None

        first = min(p.date for p in rows)
        last = max(p.date for p in rows)
        old = (
            Schedule.site_id == site.id, Schedule.source == "excel",
            Schedule.date >= first, Schedule.date <= last,
        )
        touched = or_(Schedule.claim_status == "pending", Schedule.id.in_(select(ScheduleHistory.schedule_id)))
        changed = (await db.execute(select(func.count()).select_from(Schedule).where(*old, touched))).scalar_one()
        replaced = (await db.execute(delete(Schedule).where(*old))).rowcount or 0

        linked = 0
        unknown: dict[str, str] = {}
        for p in rows:
            start_at, end_at = shift_window(p.date, p.shift_type)
            account = match(p.staff_name)
            linked += account is not None
            if p.staff_name and account is None:
                unknown.setdefault(_name_key(p.staff_name), p.staff_name)
            db.add(Schedule(
                site_id=site.id, date=p.date, shift_type=p.shift_type, start_at=start_at, end_at=end_at,
                user_id=account.id if account else None, staff_name=p.staff_name or None,
                individual=p.individual[:20] or None, is_open=p.is_open, source="excel",
            ))
        imported += len(rows)
        results.append(ImportSheetResult(
            sheet=sheet["sheet"], site_id=site.id, site_name=site.name, weeks=sheet["weeks"], shifts=len(rows),
            linked_to_accounts=linked, replaced=replaced, changed_in_app=changed,
            open_shifts=sum(p.is_open for p in rows), names_without_account=sorted(unknown.values()), date_from=first, date_to=last,
        ))

    if preview:
        await db.rollback()
    else:
        await db.commit()
    return ImportResult(imported=imported, preview=preview, sheets=results, warnings=warnings)

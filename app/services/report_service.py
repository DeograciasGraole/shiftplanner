# Rapports CSNI du DSP (médicament, crise, contention, exercice d'incendie, infirmière).
# Mêmes règles que les incidents : le staff envoie et relit les siens, les managers suivent tout.
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.reports import Report, ReportNote
from app.models.resident import Resident
from app.models.user import User
from app.schema.report import LABELS, REVIEW, ReportCreate, ReportResponse
from app.services.access import MANAGER_ROLES, ensure_site_access, is_manager, site_ids_for
from app.services.push_service import send_push

NEXT_STATUS = {"submitted": "in_review", "in_review": "closed", "closed": "in_review"}


def _for(user: User, report: Report) -> ReportResponse:
    """Les notes et la revue sont pour le bureau : le DSP voit seulement le statut."""
    res = ReportResponse.model_validate(report)
    if not is_manager(user):
        res.notes, res.review, res.review_by_name = [], {}, None
    return res


async def _get(db: AsyncSession, user: User, report_id: UUID, lock: bool = False) -> Report:
    query = select(Report).where(Report.id == report_id).execution_options(populate_existing=True)
    if lock:
        query = query.with_for_update()
    report = (await db.execute(query)).scalar_one_or_none()
    if report is not None and not is_manager(user):
        allowed = await site_ids_for(db, user)
        if report.reporter_id != user.id or report.site_id not in allowed:
            report = None  # même réponse que s'il n'existait pas
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    return report


async def create_report(db: AsyncSession, user: User, data: ReportCreate) -> ReportResponse:
    await ensure_site_access(db, user, data.site_id)
    now = datetime.now(UTC)
    if data.occurred_at > now + timedelta(minutes=5):
        raise HTTPException(status_code=422, detail="The date can't be in the future.")
    if data.occurred_at < now - timedelta(days=31):
        raise HTTPException(status_code=422, detail="This is more than 30 days old. Talk to your manager.")
    individual = data.individual or None
    if data.resident_id is not None:
        resident = await db.get(Resident, data.resident_id)
        if resident is None or resident.site_id != data.site_id:
            raise HTTPException(status_code=422, detail="This individual isn't in this house.")
        individual = resident.initials
    report = Report(
        kind=data.kind, site_id=data.site_id, resident_id=data.resident_id, individual=individual,
        occurred_at=data.occurred_at, data=data.data, review={},
        reporter_id=user.id, reporter_name=user.full_name, reporter_role=user.role,
    )
    db.add(report)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return _for(user, await _get(db, user, report.id))


async def list_reports(db: AsyncSession, user: User, kind: str | None = None) -> list[ReportResponse]:
    query = select(Report).order_by(Report.created_at.desc()).limit(500)
    if kind:
        query = query.where(Report.kind == kind)
    if not is_manager(user):
        allowed = await site_ids_for(db, user)
        query = query.where(Report.reporter_id == user.id, Report.site_id.in_(allowed))
    return [_for(user, r) for r in (await db.execute(query)).scalars()]


async def get_report(db: AsyncSession, user: User, report_id: UUID) -> ReportResponse:
    return _for(user, await _get(db, user, report_id))


async def change_status(db: AsyncSession, manager: User, report_id: UUID, new_status: str) -> ReportResponse:
    report = await _get(db, manager, report_id, lock=True)
    if NEXT_STATUS[report.status] != new_status:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Someone already updated this report. Refresh and try again.")
    report.status = new_status
    report.status_by_name = manager.full_name
    report.status_at = func.now()
    await db.commit()
    return _for(manager, await _get(db, manager, report_id))


async def save_review(db: AsyncSession, manager: User, report_id: UUID, review: dict) -> ReportResponse:
    report = await _get(db, manager, report_id, lock=True)
    try:
        report.review = REVIEW[report.kind].model_validate(review).model_dump(mode="json")
    except ValueError as e:
        raise HTTPException(status_code=422, detail="Check the review fields.") from e
    report.review_by_name = manager.full_name
    await db.commit()
    return _for(manager, await _get(db, manager, report_id))


async def add_note(db: AsyncSession, manager: User, report_id: UUID, text: str) -> ReportResponse:
    await _get(db, manager, report_id)
    db.add(ReportNote(report_id=report_id, author_id=manager.id, author_name=manager.full_name, text=text))
    await db.commit()
    return _for(manager, await _get(db, manager, report_id))


# Les notifications ne disent jamais ce qui s'est passé ni à qui.
async def notify_managers(report: ReportResponse) -> None:
    async with AsyncSessionLocal() as db:
        query = select(User.id).where(
            User.role.in_(MANAGER_ROLES), User.status == "active", User.id != report.reporter_id,
        )
        ids = list((await db.execute(query)).scalars())
    await send_push(
        ids, title=f"{report.site_name} · {LABELS[report.kind]}", body=f"Sent by {report.reporter_name}",
        group=f"reports/{report.id}", channel="incidents",
    )

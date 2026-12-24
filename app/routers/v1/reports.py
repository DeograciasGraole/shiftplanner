from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser, require_role
from app.models.user import User
from app.schema.report import Kind, ReportCreate, ReportNoteCreate, ReportResponse, ReportReview, ReportStatusChange
from app.services.report_service import (
    add_note, change_status, create_report, get_report, list_reports, notify_managers, save_review,
)

router = APIRouter()
Manager = Annotated[User, Depends(require_role("super_admin", "manager"))]
Db = Annotated[AsyncSession, Depends(get_db)]


@router.post("/reports", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
async def create_report_endpoint(data: ReportCreate, background_tasks: BackgroundTasks, db: Db, current_user: CurrentUser):
    report = await create_report(db, current_user, data)
    background_tasks.add_task(notify_managers, report)
    return report


# Mes rapports ; tous pour un manager
@router.get("/reports", response_model=list[ReportResponse])
async def list_reports_endpoint(db: Db, current_user: CurrentUser, kind: Kind | None = None):
    return await list_reports(db, current_user, kind)


@router.get("/reports/{report_id}", response_model=ReportResponse)
async def get_report_endpoint(report_id: UUID, db: Db, current_user: CurrentUser):
    return await get_report(db, current_user, report_id)


@router.post("/reports/{report_id}/status", response_model=ReportResponse)
async def change_status_endpoint(report_id: UUID, data: ReportStatusChange, db: Db, current_user: Manager):
    return await change_status(db, current_user, report_id, data.status)


@router.put("/reports/{report_id}/review", response_model=ReportResponse)
async def save_review_endpoint(report_id: UUID, data: ReportReview, db: Db, current_user: Manager):
    return await save_review(db, current_user, report_id, data.review)


@router.post("/reports/{report_id}/notes", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
async def add_note_endpoint(report_id: UUID, data: ReportNoteCreate, db: Db, current_user: Manager):
    return await add_note(db, current_user, report_id, data.text)

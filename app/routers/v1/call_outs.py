from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser, require_role
from app.models.user import User
from app.schema.call_out import CallOutCreate, CallOutDecision, CallOutResponse
from app.services.call_out_service import (
    cancel_call_out, create_call_out, decide_call_out, my_call_outs, pending_call_outs,
)

router = APIRouter()
Manager = Annotated[User, Depends(require_role("super_admin", "manager"))]
Db = Annotated[AsyncSession, Depends(get_db)]


# Prévenir qu'on ne viendra pas à un de ses shifts
@router.post("/call-outs", response_model=CallOutResponse, status_code=status.HTTP_201_CREATED)
async def create_call_out_endpoint(data: CallOutCreate, db: Db, current_user: CurrentUser):
    return await create_call_out(db, data, current_user)


@router.get("/call-outs/me", response_model=list[CallOutResponse])
async def my_call_outs_endpoint(db: Db, current_user: CurrentUser):
    return await my_call_outs(db, current_user)


# Call outs en attente de confirmation du manager
@router.get("/call-outs/pending", response_model=list[CallOutResponse])
async def pending_call_outs_endpoint(db: Db, current_user: Manager):
    return await pending_call_outs(db, current_user)


@router.post("/call-outs/{call_out_id}/cancel", response_model=CallOutResponse)
async def cancel_call_out_endpoint(call_out_id: UUID, db: Db, current_user: CurrentUser):
    return await cancel_call_out(db, call_out_id, current_user)


@router.post("/call-outs/{call_out_id}/decision", response_model=CallOutResponse)
async def decide_call_out_endpoint(call_out_id: UUID, data: CallOutDecision, db: Db, current_user: Manager):
    return await decide_call_out(db, call_out_id, data, current_user)

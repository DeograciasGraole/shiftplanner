from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser, require_role
from app.models.user import User
from app.schema.swap import SwapAnswer, SwapCreate, SwapDecision, SwapResponse
from app.services.swap_service import (
    answer_swap, cancel_swap, create_swap, decide_swap, my_swaps, pending_for_manager,
)

router = APIRouter()
Manager = Annotated[User, Depends(require_role("super_admin", "manager"))]
Db = Annotated[AsyncSession, Depends(get_db)]


# Proposer un échange à un collègue
@router.post("/swaps", response_model=SwapResponse, status_code=status.HTTP_201_CREATED)
async def create_swap_endpoint(data: SwapCreate, db: Db, current_user: CurrentUser):
    return await create_swap(db, data, current_user)


# Mes échanges : ceux que j'ai demandés et ceux qu'on me propose
@router.get("/swaps/me", response_model=list[SwapResponse])
async def my_swaps_endpoint(db: Db, current_user: CurrentUser):
    return await my_swaps(db, current_user)


# Échanges acceptés par les deux DSP, en attente du manager
@router.get("/swaps/pending", response_model=list[SwapResponse])
async def pending_swaps_endpoint(db: Db, current_user: Manager):
    return await pending_for_manager(db, current_user)


@router.post("/swaps/{swap_id}/answer", response_model=SwapResponse)
async def answer_swap_endpoint(swap_id: UUID, data: SwapAnswer, db: Db, current_user: CurrentUser):
    return await answer_swap(db, swap_id, data, current_user)


@router.post("/swaps/{swap_id}/cancel", response_model=SwapResponse)
async def cancel_swap_endpoint(swap_id: UUID, db: Db, current_user: CurrentUser):
    return await cancel_swap(db, swap_id, current_user)


@router.post("/swaps/{swap_id}/decision", response_model=SwapResponse)
async def decide_swap_endpoint(swap_id: UUID, data: SwapDecision, db: Db, current_user: Manager):
    return await decide_swap(db, swap_id, data, current_user)

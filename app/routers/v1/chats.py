from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser
from app.schema.chat import ChatKind, GroupResponse, MemberResponse, MessageCreate, MessageResponse
from app.services.chat_service import list_groups, list_members, list_messages, mark_read, notify_members, send_message

router = APIRouter()
Db = Annotated[AsyncSession, Depends(get_db)]


# Mes groupes : seulement ceux des maisons où je travaille (toutes pour un manager)
@router.get("/chats", response_model=list[GroupResponse])
async def list_groups_endpoint(db: Db, current_user: CurrentUser):
    return await list_groups(db, current_user)


@router.get("/chats/{site_id}/{kind}/messages", response_model=list[MessageResponse])
async def list_messages_endpoint(
    site_id: UUID, kind: ChatKind, db: Db, current_user: CurrentUser,
    before: datetime | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    return await list_messages(db, current_user, site_id, kind, before, limit)


@router.post("/chats/{site_id}/{kind}/messages", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def send_message_endpoint(
    site_id: UUID, kind: ChatKind, data: MessageCreate, background_tasks: BackgroundTasks,
    db: Db, current_user: CurrentUser,
):
    message = await send_message(db, current_user, site_id, kind, data.text)
    background_tasks.add_task(notify_members, message)
    return message


@router.post("/chats/{site_id}/{kind}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_read_endpoint(site_id: UUID, kind: ChatKind, db: Db, current_user: CurrentUser):
    await mark_read(db, current_user, site_id, kind)


@router.get("/chats/{site_id}/{kind}/members", response_model=list[MemberResponse])
async def list_members_endpoint(site_id: UUID, kind: ChatKind, db: Db, current_user: CurrentUser):
    return await list_members(db, current_user, site_id, kind)

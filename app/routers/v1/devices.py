from typing import Annotated

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser
from app.services.push_service import register_device

router = APIRouter()


class DeviceRegister(BaseModel):
    token: str = Field(min_length=1, max_length=512)


# Ce téléphone recevra les notifications de la personne connectée
@router.post("/devices", status_code=status.HTTP_204_NO_CONTENT)
async def register_device_endpoint(
    data: DeviceRegister, db: Annotated[AsyncSession, Depends(get_db)], current_user: CurrentUser,
):
    await register_device(db, current_user.id, data.token)

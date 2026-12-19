from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import require_role
from app.models.user import User
from app.schema.team import TeamMember
from app.services.team_service import list_team

router = APIRouter()


# Toute l'équipe avec ses maisons, pour l'admin panel
@router.get("/team", response_model=list[TeamMember])
async def list_team_endpoint(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role("super_admin", "manager"))],
):
    return await list_team(db, current_user)

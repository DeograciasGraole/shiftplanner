# Qui voit quelle maison : un employé voit sa maison (users.site_id) et celles
# ajoutées dans user_sites ; un manager ou un super admin les voit toutes.
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.userSites import UserSite

MANAGER_ROLES = ("super_admin", "manager")


def is_manager(user: User) -> bool:
    return user.role in MANAGER_ROLES


async def site_ids_for(db: AsyncSession, user: User) -> set[UUID] | None:
    """Maisons visibles par cet utilisateur ; None = toutes (manager)."""
    if is_manager(user):
        return None
    ids = set(
        (await db.execute(select(UserSite.site_id).where(UserSite.user_id == user.id))).scalars()
    )
    if user.site_id:
        ids.add(user.site_id)
    return ids


async def ensure_site_access(db: AsyncSession, user: User, site_id: UUID) -> None:
    allowed = await site_ids_for(db, user)
    if allowed is not None and site_id not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't have access to this site.",
        )

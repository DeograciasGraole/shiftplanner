from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.resident import Resident
from app.models.sites import Site
from app.models.user import User
from app.models.userSites import UserSite
from app.schema.site import ResidentCreate, ResidentUpdate, SiteCreate, SiteUpdate
from app.services.access import ensure_site_access, site_ids_for


async def get_site_or_404(db: AsyncSession, site_id: UUID) -> Site:
    site = await db.get(Site, site_id)
    if site is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site not found.")
    return site


async def list_sites(db: AsyncSession, current_user: User) -> list[Site]:
    query = select(Site).where(Site.active.is_(True)).order_by(Site.name)
    allowed = await site_ids_for(db, current_user)
    if allowed is not None:
        if not allowed:
            return []
        query = query.where(Site.id.in_(allowed))
    return list((await db.execute(query)).scalars())


async def get_site(db: AsyncSession, site_id: UUID, current_user: User) -> Site:
    site = await get_site_or_404(db, site_id)
    await ensure_site_access(db, current_user, site_id)
    return site


async def create_site(db: AsyncSession, data: SiteCreate) -> Site:
    site = Site(**data.model_dump())
    db.add(site)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A site with this name already exists.")
    await db.refresh(site)
    return site


async def update_site(db: AsyncSession, site_id: UUID, data: SiteUpdate) -> Site:
    site = await get_site_or_404(db, site_id)
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(site, key, value)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A site with this name already exists.")
    await db.refresh(site)
    return site


def _initials(full_name: str) -> str:
    return "".join(part[0] for part in full_name.split() if part)[:4].upper()


async def list_residents(db: AsyncSession, site_id: UUID, current_user: User, include_inactive: bool = False) -> list[Resident]:
    await get_site_or_404(db, site_id)
    await ensure_site_access(db, current_user, site_id)
    query = select(Resident).where(Resident.site_id == site_id).order_by(Resident.full_name)
    if not include_inactive:
        query = query.where(Resident.active.is_(True))
    return list((await db.execute(query)).scalars())


async def create_resident(db: AsyncSession, site_id: UUID, data: ResidentCreate) -> Resident:
    await get_site_or_404(db, site_id)
    resident = Resident(
        **data.model_dump(exclude={"full_name", "initials"}),
        site_id=site_id,
        full_name=data.full_name.strip(),
        initials=(data.initials or _initials(data.full_name)).upper(),
    )
    db.add(resident)
    await db.commit()
    await db.refresh(resident)
    return resident


async def update_resident(db: AsyncSession, resident_id: UUID, data: ResidentUpdate) -> Resident:
    resident = await db.get(Resident, resident_id)
    if resident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resident not found.")
    changes = data.model_dump(exclude_unset=True)
    if "initials" in changes and changes["initials"]:
        changes["initials"] = changes["initials"].upper()
    if changes.get("site_id"):
        await get_site_or_404(db, changes["site_id"])
    for key, value in changes.items():
        setattr(resident, key, value)
    await db.commit()
    await db.refresh(resident)
    return resident


async def _employee_or_404(db: AsyncSession, employee_id: str) -> User:
    user = (await db.execute(select(User).where(User.employee_id == employee_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
    return user


async def add_user_site(db: AsyncSession, site_id: UUID, employee_id: str) -> None:
    await get_site_or_404(db, site_id)
    user = await _employee_or_404(db, employee_id)
    exists = await db.get(UserSite, (user.id, site_id))
    if exists is None and user.site_id != site_id:
        db.add(UserSite(user_id=user.id, site_id=site_id))
        await db.commit()


async def remove_user_site(db: AsyncSession, site_id: UUID, employee_id: str) -> None:
    user = await _employee_or_404(db, employee_id)
    link = await db.get(UserSite, (user.id, site_id))
    if link is not None:
        await db.delete(link)
        await db.commit()

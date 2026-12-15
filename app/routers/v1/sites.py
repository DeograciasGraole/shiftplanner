from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser, require_role
from app.models.user import User
from app.schema.site import (
    ResidentCreate, ResidentResponse, ResidentUpdate, SiteCreate, SiteResponse, SiteUpdate, UserSiteLink,
)
from app.services.site_service import (
    add_user_site, create_resident, create_site, get_site, list_residents, list_sites,
    remove_user_site, update_resident, update_site,
)

router = APIRouter()
Manager = Annotated[User, Depends(require_role("super_admin", "manager"))]
Db = Annotated[AsyncSession, Depends(get_db)]


# Maisons visibles : la sienne pour un employé, toutes pour un manager
@router.get("/sites", response_model=list[SiteResponse])
async def list_sites_endpoint(db: Db, current_user: CurrentUser):
    return await list_sites(db, current_user)


@router.get("/sites/{site_id}", response_model=SiteResponse)
async def get_site_endpoint(site_id: UUID, db: Db, current_user: CurrentUser):
    return await get_site(db, site_id, current_user)


@router.post("/sites", response_model=SiteResponse, status_code=status.HTTP_201_CREATED)
async def create_site_endpoint(data: SiteCreate, db: Db, current_user: Manager):
    return await create_site(db, data)


@router.patch("/sites/{site_id}", response_model=SiteResponse)
async def update_site_endpoint(site_id: UUID, data: SiteUpdate, db: Db, current_user: Manager):
    return await update_site(db, site_id, data)


# Individus d'une maison
@router.get("/sites/{site_id}/residents", response_model=list[ResidentResponse])
async def list_residents_endpoint(site_id: UUID, db: Db, current_user: CurrentUser):
    return await list_residents(db, site_id, current_user)


@router.post("/sites/{site_id}/residents", response_model=ResidentResponse, status_code=status.HTTP_201_CREATED)
async def create_resident_endpoint(site_id: UUID, data: ResidentCreate, db: Db, current_user: Manager):
    return await create_resident(db, site_id, data)


@router.patch("/residents/{resident_id}", response_model=ResidentResponse)
async def update_resident_endpoint(resident_id: UUID, data: ResidentUpdate, db: Db, current_user: Manager):
    return await update_resident(db, resident_id, data)


# Maisons supplémentaires d'un employé
@router.post("/sites/{site_id}/staff", status_code=status.HTTP_204_NO_CONTENT)
async def add_site_staff_endpoint(site_id: UUID, data: UserSiteLink, db: Db, current_user: Manager):
    await add_user_site(db, site_id, data.employee_id)


@router.delete("/sites/{site_id}/staff/{employee_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_site_staff_endpoint(site_id: UUID, employee_id: str, db: Db, current_user: Manager):
    await remove_user_site(db, site_id, employee_id)

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser, require_role
from app.models.benefits import Benefit
from app.models.user import User
from app.schema.benefit import BenefitIn, BenefitResponse
from app.services.access import is_manager

router = APIRouter()
Manager = Annotated[User, Depends(require_role("super_admin", "manager"))]
Db = Annotated[AsyncSession, Depends(get_db)]


# Les avantages, dans l'ordre choisi ; le bureau voit aussi ceux qui sont cachés
@router.get("/benefits", response_model=list[BenefitResponse])
async def list_benefits(db: Db, current_user: CurrentUser):
    query = select(Benefit).order_by(Benefit.sort_order, Benefit.title)
    if not is_manager(current_user):
        query = query.where(Benefit.visible.is_(True))
    return list((await db.execute(query)).scalars())


@router.post("/benefits", response_model=BenefitResponse, status_code=status.HTTP_201_CREATED)
async def create_benefit(data: BenefitIn, db: Db, _: Manager):
    benefit = Benefit(**data.model_dump(mode="json"))
    db.add(benefit)
    await db.commit()
    await db.refresh(benefit)
    return benefit


async def _get(db: AsyncSession, benefit_id: UUID) -> Benefit:
    benefit = await db.get(Benefit, benefit_id)
    if benefit is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Benefit not found.")
    return benefit


@router.put("/benefits/{benefit_id}", response_model=BenefitResponse)
async def update_benefit(benefit_id: UUID, data: BenefitIn, db: Db, _: Manager):
    benefit = await _get(db, benefit_id)
    for key, value in data.model_dump(mode="json").items():
        setattr(benefit, key, value)
    await db.commit()
    await db.refresh(benefit)
    return benefit


@router.delete("/benefits/{benefit_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_benefit(benefit_id: UUID, db: Db, _: Manager):
    await db.delete(await _get(db, benefit_id))
    await db.commit()

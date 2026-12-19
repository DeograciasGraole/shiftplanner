from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser, require_role
from app.models.user import User
from app.schema.pay import PayPeriodResponse, TeamPayResponse
from app.services.pay_service import my_pay_period, staff_pay_period, team_pay

router = APIRouter()
Manager = Annotated[User, Depends(require_role("super_admin", "manager"))]
Db = Annotated[AsyncSession, Depends(get_db)]
Day = Annotated[date | None, Query(ge=date(2020, 1, 1), le=date(2100, 1, 1))]


# Mes heures et ma paie estimée pour la période qui contient ce jour (aujourd'hui par défaut).
# Seulement les miennes : le taux horaire d'un collègue n'est jamais visible ici.
@router.get("/pay/me", response_model=PayPeriodResponse)
async def my_pay_endpoint(db: Db, current_user: CurrentUser, day: Day = None):
    return await my_pay_period(db, current_user, day)


# Les heures de toute l'équipe, pour les managers
@router.get("/pay/team", response_model=TeamPayResponse)
async def team_pay_endpoint(db: Db, current_user: Manager, day: Day = None):
    return await team_pay(db, current_user, day)


@router.get("/pay/staff/{employee_id}", response_model=PayPeriodResponse)
async def staff_pay_endpoint(employee_id: str, db: Db, current_user: Manager, day: Day = None):
    return await staff_pay_period(db, current_user, employee_id, day)

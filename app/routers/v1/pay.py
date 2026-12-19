from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser
from app.schema.pay import PayPeriodResponse
from app.services.pay_service import my_pay_period

router = APIRouter()


# Mes heures et ma paie estimée pour la période qui contient ce jour (aujourd'hui par défaut).
# Seulement les miennes : le taux horaire d'un collègue n'est jamais visible ici.
@router.get("/pay/me", response_model=PayPeriodResponse)
async def my_pay_endpoint(
    db: Annotated[AsyncSession, Depends(get_db)], current_user: CurrentUser,
    day: Annotated[date | None, Query(ge=date(2020, 1, 1), le=date(2100, 1, 1))] = None,
):
    return await my_pay_period(db, current_user, day)

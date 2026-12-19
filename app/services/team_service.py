from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.userSites import UserSite
from app.schema.employee import EmployeeResponse
from app.schema.team import TeamMember
from app.services.employee_service import STAFF_ROLES
from app.services.pay_service import can_see_rate


async def list_team(db: AsyncSession, viewer: User) -> list[TeamMember]:
    extra: dict[UUID, list[UUID]] = {}
    for link in (await db.execute(select(UserSite))).scalars():
        extra.setdefault(link.user_id, []).append(link.site_id)
    team = []
    for user in (await db.execute(select(User).order_by(User.full_name))).scalars():
        data = EmployeeResponse.model_validate(user).model_dump()
        if not can_see_rate(viewer, user):
            data["hourly_rate"] = None
        team.append(TeamMember(**data, extra_site_ids=extra.get(user.id, []), can_edit=user.role in STAFF_ROLES))
    return team

from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

from app.schema.schedule import ScheduleResponse


class SwapCreate(BaseModel):
    give_schedule_id: UUID
    take_schedule_id: UUID | None = None
    # Seulement si l'on donne son shift sans en reprendre un
    coworker_id: UUID | None = None
    message: str | None = Field(default=None, max_length=500)


class SwapAnswer(BaseModel):
    accept: bool


class SwapDecision(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=500)


class SwapPerson(BaseModel):
    id: UUID
    full_name: str
    model_config = ConfigDict(from_attributes=True)


class SwapResponse(BaseModel):
    id: UUID
    status: str
    message: str | None
    manager_note: str | None
    requester: SwapPerson
    coworker: SwapPerson
    give: ScheduleResponse
    take: ScheduleResponse | None
    coworker_answered_at: datetime | None
    decided_at: datetime | None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)

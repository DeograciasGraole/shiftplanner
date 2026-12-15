from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

from app.schema.schedule import ScheduleResponse
from app.schema.swap import SwapPerson


class CallOutCreate(BaseModel):
    schedule_id: UUID
    reason: Literal["Sick", "Family", "Transportation", "Other"]
    note: str | None = Field(default=None, max_length=500)


class CallOutDecision(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=500)


class CallOutResponse(BaseModel):
    id: UUID
    status: str
    reason: str
    note: str | None
    manager_note: str | None
    requester: SwapPerson
    schedule: ScheduleResponse
    decided_at: datetime | None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)

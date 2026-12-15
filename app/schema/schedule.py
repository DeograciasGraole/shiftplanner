from datetime import date, datetime, time
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

ShiftType = Literal["day", "evening", "overnight", "float", "shadow"]


# Données reçues pour ajouter un shift au planning
class ScheduleCreate(BaseModel):
    site_id: UUID
    date: date
    shift_type: ShiftType
    # Heures locales (New Hampshire) ; par défaut celles du type de shift
    start_time: time | None = None
    end_time: time | None = None
    employee_id: str | None = Field(default=None, max_length=50)
    staff_name: str | None = Field(default=None, max_length=150)
    individual: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=500)
    is_open: bool = False

    @model_validator(mode="after")
    def open_or_staffed(self):
        if self.is_open and (self.employee_id or self.staff_name):
            raise ValueError("An open shift can't have a staff member.")
        return self


class ScheduleUpdate(BaseModel):
    shift_type: ShiftType | None = None
    start_time: time | None = None
    end_time: time | None = None
    employee_id: str | None = Field(default=None, max_length=50)
    staff_name: str | None = Field(default=None, max_length=150)
    individual: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=500)
    is_open: bool | None = None


class ClaimDecision(BaseModel):
    approve: bool


class ScheduleResponse(BaseModel):
    id: UUID
    site_id: UUID
    date: date
    shift_type: str
    start_at: datetime
    end_at: datetime
    user_id: UUID | None
    staff_name: str | None
    individual: str | None
    note: str | None
    is_open: bool
    claim_status: str
    claimed_by: UUID | None
    source: str
    model_config = ConfigDict(from_attributes=True)


class ScheduleHistoryResponse(BaseModel):
    id: UUID
    action: str
    detail: str | None
    actor_id: UUID | None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class ImportSheetResult(BaseModel):
    sheet: str
    site_id: UUID | None
    site_name: str | None
    weeks: int
    shifts: int
    linked_to_accounts: int
    replaced: int
    date_from: date | None
    date_to: date | None


class ImportResult(BaseModel):
    imported: int
    sheets: list[ImportSheetResult]
    warnings: list[str]

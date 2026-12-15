from datetime import datetime
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


# Demande de correction de l'heure d'arrivée (« le collègue m'a attendu », oubli…)
class ArrivalAdjustment(BaseModel):
    requested_clock_in_at: datetime
    reason: str = Field(min_length=3, max_length=160)
    coworker: str | None = Field(default=None, max_length=100)


class ClockIn(BaseModel):
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    schedule_id: UUID | None = None
    site_id: UUID | None = None
    adjustment: ArrivalAdjustment | None = None


class ClockOut(BaseModel):
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    # Note du jour, obligatoire
    note: str = Field(min_length=1, max_length=2000)


class ShiftResponse(BaseModel):
    id: UUID
    user_id: UUID
    site_id: UUID
    schedule_id: UUID | None
    clock_in_at: datetime
    clock_out_at: datetime | None
    hours_worked: Decimal | None
    note: str | None
    status: str
    approval_status: str
    requested_clock_in_at: datetime | None
    adjust_reason: str | None
    adjust_coworker: str | None
    adjust_status: str | None
    model_config = ConfigDict(from_attributes=True)

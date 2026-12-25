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


# Demande de correction de l'heure de départ (« j'ai oublié de pointer en partant »)
class DepartureAdjustment(BaseModel):
    requested_clock_out_at: datetime
    reason: str = Field(min_length=3, max_length=160)


class ClockOut(BaseModel):
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    # Note du jour, obligatoire
    note: str = Field(min_length=1, max_length=2000)
    adjustment: DepartureAdjustment | None = None


# Note du jour d'un shift arrêté automatiquement, et l'heure de départ réelle si elle est différente
class ForgottenNote(BaseModel):
    note: str = Field(min_length=1, max_length=2000)
    adjustment: DepartureAdjustment | None = None


class CorrectionDecision(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=300)


# Le manager corrige un pointage (clock out oublié, mauvaise heure) ; une heure non envoyée ne change pas
class ShiftTimes(BaseModel):
    clock_in_at: datetime | None = None
    clock_out_at: datetime | None = None
    reason: str = Field(min_length=3, max_length=160)


# Approuver ou refuser les heures de plusieurs shifts à la fois
class HoursApproval(BaseModel):
    shift_ids: list[UUID] = Field(min_length=1, max_length=500)
    approve: bool


class HoursApprovalResult(BaseModel):
    updated: int
    # Laissés tels quels : en cours, correction d'heure en attente, ou les heures du manager lui-même
    skipped: int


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
    requested_clock_out_at: datetime | None
    out_adjust_reason: str | None
    out_adjust_status: str | None
    adjust_manager_note: str | None
    auto_stopped: bool = False
    model_config = ConfigDict(from_attributes=True)


# Pour le manager : le pointage, avec le nom de l'employé et de la maison
class CorrectionResponse(ShiftResponse):
    staff_name: str
    site_name: str
    scheduled_start_at: datetime | None
    scheduled_end_at: datetime | None


# Shift du planning commencé depuis 15 min sans clock in
class MissedClockIn(BaseModel):
    schedule_id: UUID
    site_id: UUID
    site_name: str
    user_id: UUID
    staff_name: str
    shift_type: str
    start_at: datetime
    end_at: datetime
    minutes_late: int

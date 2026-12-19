from datetime import date, datetime, time
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator

# Dans ScheduleUpdate, le champ « date » cacherait le type du même nom
Day = date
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
    # Vrai quand le manager confirme deux shifts en même temps pour la même personne
    allow_overlap: bool = False

    @model_validator(mode="after")
    def open_or_staffed(self):
        if self.is_open and (self.employee_id or self.staff_name):
            raise ValueError("An open shift can't have a staff member.")
        return self


class ScheduleUpdate(BaseModel):
    # Déplacer le shift : autre jour ou autre maison
    site_id: UUID | None = None
    date: Day | None = None
    shift_type: ShiftType | None = None
    start_time: time | None = None
    end_time: time | None = None
    employee_id: str | None = Field(default=None, max_length=50)
    staff_name: str | None = Field(default=None, max_length=150)
    individual: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=500)
    is_open: bool | None = None
    allow_overlap: bool = False


# Copier une semaine (lundi → dimanche) vers une autre, pour une maison ou toutes
class WeekCopy(BaseModel):
    from_monday: date
    to_monday: date
    site_id: UUID | None = None

    @model_validator(mode="after")
    def mondays(self):
        if self.from_monday.weekday() or self.to_monday.weekday():
            raise ValueError("Weeks start on a Monday.")
        if self.from_monday == self.to_monday:
            raise ValueError("Choose another week.")
        return self


class WeekCopyResult(BaseModel):
    copied: int
    # Maisons déjà remplies cette semaine-là : rien n'y est ajouté
    skipped_sites: list[str]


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
    # Parmi les shifts remplacés : ceux modifiés dans Shifty depuis l'import (échange, open shift pris…)
    changed_in_app: int = 0
    open_shifts: int = 0
    names_without_account: list[str] = []
    date_from: date | None
    date_to: date | None


class ImportResult(BaseModel):
    imported: int
    preview: bool = False
    sheets: list[ImportSheetResult]
    warnings: list[str]

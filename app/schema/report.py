# Formulaires CSNI remplis par le DSP (sauf l'incident, à part) et la partie revue du bureau.
# Les champs suivent les formulaires papier de https://csni.org/statewide-forms
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator


def _text(n: int, need: bool = False):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1 if need else 0, max_length=n)]


Short, Line, Long = _text(60), _text(200), _text(5000)
Need = _text(5000, need=True)
Kind = Literal["medication", "seizure", "restraint", "fire_drill", "nursing"]

# ── Medication Occurrence Report ────────────────────────────────────
MED_TYPES = {
    "Wrong med", "Wrong time", "Wrong dose", "Wrong person", "Wrong route", "Omission",
    "Med log error", "Controlled drug count not done", "Controlled drug count incorrect",
    "Missing med", "Unauthorized person administered med", "Other",
}


class Medication(BaseModel):
    name: _text(120, need=True)
    dose: Short | None = None
    frequency: Short | None = None
    route: Short | None = None
    purpose: Line | None = None


class MedicationData(BaseModel):
    types: list[str] = Field(min_length=1, max_length=12)
    other: Line | None = None
    medications: list[Medication] = Field(min_length=1, max_length=10)
    what_happened: Need
    nurse_notified_at: AwareDatetime | None = None
    nurse_notified_by: _text(100) | None = None
    nurse_instructions: Long | None = None
    # Page 2 : la personne responsable
    responsible_name: _text(100) | None = None
    how_why: Long | None = None
    prevention: Long | None = None

    @model_validator(mode="after")
    def known(self):
        if set(self.types) - MED_TYPES:
            raise ValueError("Unknown medication occurrence type.")
        return self


class MedicationReview(BaseModel):  # NURSE TRAINER REVIEW
    type: Long | None = None
    cause: Long | None = None
    recommendations: Long | None = None


# ── Seizure Report ──────────────────────────────────────────────────
SIGNS = {
    "mental": {"Vacant", "Unconscious", "Unresponsive to directions"},
    "color": {"Pale", "Bluish", "Bluish mouth only"},
    "eyes": {"Turned left", "Turned right", "Rolled up", "Stared straight ahead", "Blinking/fluttering", "Closed eyes"},
    "mouth": {"Chewing motion", "Swallowed", "Smacked lips"},
    "movement": {"Right arm", "Left arm", "Right leg", "Left leg", "Jack knifed", "Repetitive", "Purposeful movement"},
    "tone": {"Whole body", "Right arm", "Left arm", "Right leg", "Left leg", "Fell down"},
    "incontinent": {"Bladder", "Bowel"},
    "voice": {"Continuous cry", "Talked"},
    "breathing": {"Stopped breathing"},
}
AFTER = {"Awake", "Sleepy", "Confused", "Unable to arouse"}


class SeizureData(BaseModel):
    duration_minutes: Annotated[int, Field(ge=0, le=600)]
    duration_seconds: Annotated[int, Field(ge=0, le=59)] = 0
    location: Line | None = None
    doing_before: Long | None = None
    typical: Literal["yes", "no", "unknown"] = "unknown"
    signs: dict[str, list[Short]] = Field(default_factory=dict)
    other_signs: Line | None = None
    stopped_breathing_for: Short | None = None
    after: list[Short] = Field(default_factory=list, max_length=4)
    after_other: Line | None = None
    comments: Long | None = None  # y compris le PRN donné

    @model_validator(mode="after")
    def known(self):
        for group, chosen in self.signs.items():
            if group not in SIGNS or set(chosen) - SIGNS[group]:
                raise ValueError("Unknown seizure sign.")
        if set(self.after) - AFTER:
            raise ValueError("Unknown state after the seizure.")
        return self


class EmptyReview(BaseModel):
    pass


# ── Emergency Physical Restraint Report ─────────────────────────────
REASONS = {
    "Substantial risk of serious physical harm/injury to self or others",
    "Occurrence of serious physical harm/injury to self or others",
    "Substantial risk of serious destructive behavior",
    "Occurrence of serious destructive behavior",
}


class RestraintData(BaseModel):
    least_restrictive: Need
    reasons: list[str] = Field(min_length=1, max_length=4)
    intervention: Need
    duration_minutes: Annotated[int, Field(ge=0, le=600)]
    behavior_plan: bool | None = None
    part_of_plan: bool | None = None
    response_during: Long | None = None
    response_after: Long | None = None
    injury_checked: bool
    injury_note: Long | None = None
    staff: _text(500, need=True)

    @model_validator(mode="after")
    def known(self):
        if set(self.reasons) - REASONS:
            raise ValueError("Unknown restraint reason.")
        return self


class RestraintReview(BaseModel):  # REVIEWS : Program Manager
    pm_review: Long | None = None
    program: _text(100) | None = None  # MANDT, MOAB…
    staff_certified: bool | None = None
    agency_review: Long | None = None


# ── Fire Drill Form (une ligne par exercice) ─────────────────────────
class FireDrillData(BaseModel):
    awake: bool
    evacuation_seconds: Annotated[int, Field(ge=0, le=7200)]
    exit_used: _text(100, need=True)
    assistance: Line | None = None
    alarm_tested: bool
    participants: Line | None = None  # initiales
    comments: Long | None = None
    smoke_batteries_replaced: date | None = None
    co_batteries_replaced: date | None = None
    furnace_serviced: date | None = None


# ── Nursing/Medical Intervention Report ─────────────────────────────
class NursingData(BaseModel):
    injury: Need
    follow_up: Long | None = None
    contact: Literal["phone", "in_person"] | None = None
    treatment: Long | None = None
    clinician: _text(100) | None = None
    facility: _text(100) | None = None  # PCP, ER…
    seen_at: AwareDatetime | None = None
    physician_order: bool | None = None


DATA = {
    "medication": MedicationData, "seizure": SeizureData, "restraint": RestraintData,
    "fire_drill": FireDrillData, "nursing": NursingData,
}
REVIEW = {
    "medication": MedicationReview, "seizure": EmptyReview, "restraint": RestraintReview,
    "fire_drill": EmptyReview, "nursing": EmptyReview,
}
LABELS = {
    "medication": "Medication occurrence", "seizure": "Seizure report", "restraint": "Emergency restraint",
    "fire_drill": "Fire drill", "nursing": "Nursing intervention",
}


class ReportCreate(BaseModel):
    kind: Kind
    site_id: UUID
    resident_id: UUID | None = None
    individual: _text(100) | None = None
    occurred_at: AwareDatetime
    data: dict

    @model_validator(mode="after")
    def check(self):
        self.data = DATA[self.kind].model_validate(self.data).model_dump(mode="json")
        if self.kind != "fire_drill" and not (self.individual or self.resident_id):
            raise ValueError("Choose the individual.")
        return self


class ReportReview(BaseModel):
    review: dict


class ReportStatusChange(BaseModel):
    status: Literal["in_review", "closed"]


class ReportNoteCreate(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class ReportNoteResponse(BaseModel):
    id: UUID
    author_name: str
    text: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class ReportResponse(BaseModel):
    id: UUID
    kind: str
    site_id: UUID
    site_name: str
    resident_id: UUID | None
    individual: str | None
    reporter_id: UUID | None
    reporter_name: str
    reporter_role: str
    occurred_at: datetime
    data: dict
    review: dict
    review_by_name: str | None
    status: str
    status_by_name: str | None
    status_at: datetime | None
    created_at: datetime
    notes: list[ReportNoteResponse]
    model_config = ConfigDict(from_attributes=True)

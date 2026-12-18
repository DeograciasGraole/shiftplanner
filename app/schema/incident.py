from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

# Mêmes catégories que la première version de Shifty
BEHAVIOR = {
    "Behavior incident – no behavior plan",
    "Behavior incident w/behavior plan",
    "Mental Health episode (suicidal ideation, unusual emotional moods, etc.)",
    "Physical Restraint utilized",
}
CATEGORIES = BEHAVIOR | {
    "Hospitalization – medical – admittance not ER visit",
    "Hospitalization – psychiatric – admittance not ER visit",
    "Injury of individual not requiring medical intervention",
    "Injury of individual requiring medical intervention",
    "Illness of individual not requiring medical intervention",
    "Illness of individual requiring medical intervention",
    "Seizure",
    "Medication refusal",
    "Fall",
    "Other (Medical)",
    "Possible/suspected violation of client rights",
    "Individual missing/eloped (even temporarily)",
    "Police involvement",
    "Theft",
    "Assault",
    "Sexual Assault",
    "Car Accident",
    "Fire hazard/arson",
    "Other (Social)",
}
# Pour celles-ci, vérifier le corps de l'individu est obligatoire
BODY_CHECK = {
    "Injury of individual not requiring medical intervention",
    "Injury of individual requiring medical intervention",
    "Seizure",
    "Fall",
    "Assault",
    "Sexual Assault",
    "Car Accident",
    "Physical Restraint utilized",
    "Behavior incident – no behavior plan",
    "Behavior incident w/behavior plan",
}


def _text(n: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, max_length=n)]


Short, Line, Long = _text(50), _text(200), _text(5000)
Minutes = Annotated[int, Field(ge=0, le=1440)]


class Seizure(BaseModel):
    start_time: Short | None = None
    duration_minutes: Minutes
    type: Short | None = None
    rescue_med_given: bool | None = None
    rescue_med: Line | None = None
    ems_called: bool | None = None
    recovery: Long | None = None


class Behavior(BaseModel):
    types: list[Short] = Field(min_length=1, max_length=10)
    intensity: Literal["Low", "Moderate", "High"] | None = None
    duration_minutes: Minutes | None = None
    prn_given: bool | None = None
    prn: Line | None = None
    restraint_minutes: Minutes | None = None


class Fall(BaseModel):
    location: Line | None = None
    witnessed: bool | None = None
    head_struck: bool | None = None
    got_up_alone: bool | None = None


class MedicationRefusal(BaseModel):
    medication: Line | None = None
    attempts: Annotated[int, Field(ge=0, le=50)] | None = None
    nurse_notified: bool | None = None


class Details(BaseModel):
    seizure: Seizure | None = None
    behavior: Behavior | None = None
    fall: Fall | None = None
    medication_refusal: MedicationRefusal | None = None
    # Ligne « Other: » du formulaire papier
    other_medical: Line | None = None
    other_social: Line | None = None


class BodyMark(BaseModel):
    person: Literal["individual", "staff"]
    view: Literal["front", "back"]
    zone: Short
    label: Short
    types: list[Short] = Field(min_length=1, max_length=9)
    note: Line | None = None


class BodyCheck(BaseModel):
    marks: list[BodyMark] = Field(default_factory=list, max_length=60)
    individual_no_injury: bool = False
    injured_staff_name: _text(100) | None = None


class Notified(BaseModel):
    relationship: _text(60)
    name: _text(100)
    contacted_at: AwareDatetime | None = None
    method: _text(60) | None = None
    by_whom: _text(100) | None = None


class IncidentCreate(BaseModel):
    site_id: UUID
    resident_id: UUID | None = None
    individual: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    occurred_at: AwareDatetime
    location: Line | None = None
    staff_names: _text(500) | None = None
    categories: list[str] = Field(min_length=1, max_length=30)
    details: Details = Details()
    before: Long | None = None
    occurred: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
    actions: Long | None = None
    body_check: BodyCheck = BodyCheck()
    notified: list[Notified] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def complete(self):
        chosen = set(self.categories)
        if chosen - CATEGORIES:
            raise ValueError("Unknown incident type.")
        d = self.details
        if "Seizure" in chosen and d.seizure is None:
            raise ValueError("Add how long the seizure lasted.")
        if chosen & BEHAVIOR and d.behavior is None:
            raise ValueError("Add the type of behavior.")
        check = self.body_check
        marked = any(m.person == "individual" for m in check.marks)
        if chosen & BODY_CHECK and not marked and not check.individual_no_injury:
            raise ValueError("Complete the body check of the individual.")
        if marked:
            check.individual_no_injury = False
        return self


class IncidentStatusChange(BaseModel):
    status: Literal["in_review", "closed"]


class IncidentNoteCreate(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class IncidentNoteResponse(BaseModel):
    id: UUID
    author_name: str
    text: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class IncidentResponse(BaseModel):
    id: UUID
    site_id: UUID
    site_name: str
    resident_id: UUID | None
    individual: str
    reporter_id: UUID | None
    reporter_name: str
    reporter_role: str
    occurred_at: datetime
    location: str | None
    staff_names: str | None
    categories: list[str]
    details: Details
    before: str | None
    occurred: str
    actions: str | None
    body_check: BodyCheck
    notified: list[Notified]
    status: str
    status_by_name: str | None
    status_at: datetime | None
    created_at: datetime
    notes: list[IncidentNoteResponse]
    model_config = ConfigDict(from_attributes=True)

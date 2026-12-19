from datetime import date, datetime
from typing import Annotated
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, StringConstraints


# Données reçues pour créer une maison
class SiteCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=80)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    clock_radius_m: int = Field(default=200, ge=25, le=5000)


class SiteUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    address: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=80)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    clock_radius_m: int | None = Field(default=None, ge=25, le=5000)
    active: bool | None = None


class SiteResponse(BaseModel):
    id: UUID
    name: str
    address: str | None
    city: str | None
    latitude: float | None
    longitude: float | None
    clock_radius_m: int
    active: bool
    model_config = ConfigDict(from_attributes=True)


Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Tags = Annotated[list[Tag], Field(max_length=30)]


# Ce que l'équipe de la maison doit savoir sur un individu
class ResidentDetails(BaseModel):
    date_of_birth: date | None = None
    allergies: Tags = []
    dietary: Tags = []
    behaviors: Tags = []
    likes: Tags = []
    medical_notes: str | None = Field(default=None, max_length=3000)
    important_notes: str | None = Field(default=None, max_length=3000)


# Individus d'une maison
class ResidentCreate(ResidentDetails):
    full_name: str = Field(min_length=2, max_length=150)
    initials: str | None = Field(default=None, min_length=1, max_length=10)


class ResidentUpdate(ResidentDetails):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    initials: str | None = Field(default=None, min_length=1, max_length=10)
    site_id: UUID | None = None
    active: bool | None = None


class ResidentResponse(ResidentDetails):
    id: UUID
    site_id: UUID
    full_name: str
    initials: str
    active: bool
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


# Ajouter / retirer une maison à un employé (floater, manager de plusieurs maisons)
class UserSiteLink(BaseModel):
    employee_id: str = Field(min_length=1, max_length=50)

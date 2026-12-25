from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

COLORS = ("coral", "lime", "sky", "peach", "butter", "lavender", "plain")
ICONS = ("shield", "piggy", "school", "file", "beach", "wallet", "heart", "tag", "info")

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class BenefitLink(BaseModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=500)]

    @field_validator("url")
    @classmethod
    def https_only(cls, v: str) -> str:
        # Le téléphone ouvre ces liens : seulement des pages web sûres
        if not v.lower().startswith("https://"):
            raise ValueError("Links must start with https://")
        return v


class BenefitIn(BaseModel):
    title: Short
    subtitle: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    color: Literal[COLORS] = "coral"
    icon: Literal[ICONS] = "info"
    intro: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] | None = None
    points: list[Line] = Field(default_factory=list, max_length=15)
    links: list[BenefitLink] = Field(default_factory=list, max_length=20)
    contact_email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")] | None = None
    sort_order: int = Field(default=0, ge=0, le=999)
    visible: bool = True

    @field_validator("subtitle", "intro", "contact_email", mode="before")
    @classmethod
    def blank_is_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v


class BenefitResponse(BenefitIn):
    id: UUID
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)

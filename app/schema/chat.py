from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator

ChatKind = Literal["house", "team"]


class MessageCreate(BaseModel):
    text: str = Field(max_length=2000)

    @field_validator("text")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Write a message first.")
        return v


class MessageResponse(BaseModel):
    id: UUID
    site_id: UUID
    kind: ChatKind
    sender_id: UUID | None
    sender_name: str
    sender_role: str
    text: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class GroupResponse(BaseModel):
    site_id: UUID
    site_name: str
    kind: ChatKind
    unread: int
    last_message: MessageResponse | None


class MemberResponse(BaseModel):
    id: UUID
    full_name: str
    role: str
    model_config = ConfigDict(from_attributes=True)

from __future__ import annotations
import uuid
from datetime import datetime
from sqlalchemy import Uuid, String, DateTime, ForeignKey, CheckConstraint, Index, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.schedules import Schedule
from app.models.user import User

CALL_OUT_REASONS = ("Sick", "Family", "Transportation", "Other")


# Call out : le DSP prévient qu'il ne viendra pas. Le manager confirme,
# et le shift devient un open shift que les collègues peuvent prendre.
class CallOut(Base):
    __tablename__ = "call_outs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_manager','approved','rejected','cancelled')",
            name="ck_call_outs_status",
        ),
        Index("ix_call_outs_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    requester_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    schedule_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("schedules.id", ondelete="CASCADE"), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(String(30), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending_manager")
    manager_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    requester: Mapped[User] = relationship(foreign_keys=[requester_id], lazy="selectin")
    schedule: Mapped[Schedule] = relationship(foreign_keys=[schedule_id], lazy="selectin")

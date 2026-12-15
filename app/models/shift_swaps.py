from __future__ import annotations
import uuid
from datetime import datetime
from sqlalchemy import Uuid, String, DateTime, ForeignKey, CheckConstraint, Index, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.schedules import Schedule
from app.models.user import User

SWAP_STATUSES = ("pending_coworker", "pending_manager", "approved", "declined", "rejected", "cancelled")
PENDING_SWAP = ("pending_coworker", "pending_manager")


# Échange de shift entre deux DSP : le collègue accepte d'abord, puis le manager approuve.
# Le planning ne change qu'à l'approbation du manager.
class ShiftSwap(Base):
    __tablename__ = "shift_swaps"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_coworker','pending_manager','approved','declined','rejected','cancelled')",
            name="ck_shift_swaps_status",
        ),
        Index("ix_shift_swaps_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    requester_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    coworker_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    # Le shift que je donne, et celui du collègue que je prends en échange (facultatif)
    give_schedule_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("schedules.id", ondelete="CASCADE"), nullable=False)
    take_schedule_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("schedules.id", ondelete="CASCADE"), nullable=True)
    message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending_coworker")
    manager_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    coworker_answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    requester: Mapped[User] = relationship(foreign_keys=[requester_id], lazy="selectin")
    coworker: Mapped[User] = relationship(foreign_keys=[coworker_id], lazy="selectin")
    give: Mapped[Schedule] = relationship(foreign_keys=[give_schedule_id], lazy="selectin")
    take: Mapped[Schedule | None] = relationship(foreign_keys=[take_schedule_id], lazy="selectin")

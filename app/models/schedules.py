from __future__ import annotations
import uuid
from datetime import date, datetime
from sqlalchemy import (
    Uuid, String, Boolean, Date, DateTime, ForeignKey, CheckConstraint, Index, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

SHIFT_TYPES = ("day", "evening", "overnight", "float", "shadow")
CLAIM_STATUSES = ("none", "pending", "approved", "rejected")


# Un shift prévu au planning (importé de l'Excel ou ajouté par un manager)
class Schedule(Base):
    __tablename__ = "schedules"
    __table_args__ = (
        CheckConstraint("end_at > start_at", name="ck_schedules_end_after_start"),
        CheckConstraint(
            "claim_status IN ('none','pending','approved','rejected')",
            name="ck_schedules_claim_status",
        ),
        Index("ix_schedules_site_date", "site_id", "date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    site_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("sites.id", ondelete="CASCADE"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    shift_type: Mapped[str] = mapped_column(String(20), nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # Le compte de l'employé s'il est connu, sinon seulement le nom écrit dans l'Excel
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    staff_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    # Initiales de l'individu suivi pendant ce shift (« CD », « JS »…)
    individual: Mapped[str | None] = mapped_column(String(20), nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Open shift : un DSP peut le demander, le manager valide
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    claim_status: Mapped[str] = mapped_column(String(20), nullable=False, default="none")
    claimed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    source: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

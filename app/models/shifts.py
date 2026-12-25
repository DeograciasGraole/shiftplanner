from __future__ import annotations
import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import (
    Uuid, String, Float, Numeric, DateTime, Boolean, ForeignKey, CheckConstraint, Index, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


# Un pointage : arrivée (clock in) puis départ (clock out) d'un employé.
# Les heures viennent toujours de l'horloge du serveur, jamais du téléphone.
class Shift(Base):
    __tablename__ = "shifts"
    __table_args__ = (
        CheckConstraint("clock_out_at IS NULL OR clock_out_at > clock_in_at", name="ck_shifts_out_after_in"),
        CheckConstraint("hours_worked IS NULL OR (hours_worked >= 0 AND hours_worked <= 24)", name="ck_shifts_hours_range"),
        CheckConstraint("status IN ('active','completed')", name="ck_shifts_status"),
        CheckConstraint("approval_status IN ('pending','approved','rejected')", name="ck_shifts_approval"),
        # Un seul shift en cours par employé
        Index("ux_shifts_one_active_per_user", "user_id", unique=True, postgresql_where=text("status = 'active'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    site_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("sites.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("schedules.id", ondelete="SET NULL"), nullable=True
    )

    clock_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    clock_in_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    clock_in_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    clock_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    clock_out_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    clock_out_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    hours_worked: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)

    # Note du jour, obligatoire au clock out
    note: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    approval_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")

    # Demande de correction de l'heure d'arrivée (au plus 1 h plus tôt ou plus tard)
    requested_clock_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    adjust_reason: Mapped[str | None] = mapped_column(String(160), nullable=True)
    adjust_coworker: Mapped[str | None] = mapped_column(String(100), nullable=True)
    adjust_status: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Demande de correction de l'heure de départ (clock out oublié)
    requested_clock_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    out_adjust_reason: Mapped[str | None] = mapped_column(String(160), nullable=True)
    out_adjust_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Réponse du manager à une correction refusée
    adjust_manager_note: Mapped[str | None] = mapped_column(String(300), nullable=True)

    # Clock out oublié : rappel envoyé 15 min après la fin, arrêt automatique à 30 min
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    auto_stopped: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

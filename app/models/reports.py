from __future__ import annotations
import uuid
from datetime import datetime
from sqlalchemy import Uuid, String, DateTime, ForeignKey, CheckConstraint, Index, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.sites import Site

KINDS = ("medication", "seizure", "restraint", "fire_drill", "nursing")


# Note de suivi d'un manager sur un rapport
class ReportNote(Base):
    __tablename__ = "report_notes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    author_name: Mapped[str] = mapped_column(String(150), nullable=False)
    text: Mapped[str] = mapped_column(String(2000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# Formulaires du DSP (CSNI) autres que l'incident : erreur de médicament, crise,
# contention, exercice d'incendie, intervention infirmière.
# `data` garde les champs du formulaire papier, `review` la partie du manager ou de l'infirmière.
class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint("kind IN ('medication','seizure','restraint','fire_drill','nursing')", name="ck_reports_kind"),
        CheckConstraint("status IN ('submitted','in_review','closed')", name="ck_reports_status"),
        Index("ix_reports_kind_created", "kind", "created_at"),
        Index("ix_reports_site_created", "site_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("sites.id", ondelete="RESTRICT"), nullable=False)
    resident_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("residents.id", ondelete="SET NULL"), nullable=True)
    individual: Mapped[str | None] = mapped_column(String(100), nullable=True)  # initiales ; vide pour un exercice d'incendie
    reporter_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    reporter_name: Mapped[str] = mapped_column(String(150), nullable=False)
    reporter_role: Mapped[str] = mapped_column(String(20), nullable=False)

    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    review: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    review_by_name: Mapped[str | None] = mapped_column(String(150), nullable=True)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="submitted")
    status_by_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    status_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    site: Mapped[Site] = relationship(lazy="selectin")
    notes: Mapped[list[ReportNote]] = relationship(
        lazy="selectin", order_by=ReportNote.created_at, cascade="all, delete-orphan",
    )

    @property
    def site_name(self) -> str:
        return self.site.name

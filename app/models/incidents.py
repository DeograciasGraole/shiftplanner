from __future__ import annotations
import uuid
from datetime import datetime
from sqlalchemy import Uuid, String, Text, DateTime, ForeignKey, CheckConstraint, Index, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.incidentNotes import IncidentNote
from app.models.sites import Site


# Rapport d'incident : envoyé par le staff de la maison, suivi par un manager.
# Le contenu ne change plus après l'envoi ; seuls le statut et les notes évoluent.
class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint("status IN ('submitted','in_review','closed')", name="ck_incidents_status"),
        Index("ix_incidents_site_created", "site_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("sites.id", ondelete="RESTRICT"), nullable=False)
    resident_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("residents.id", ondelete="SET NULL"), nullable=True)
    individual: Mapped[str] = mapped_column(String(100), nullable=False)  # initiales
    reporter_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    reporter_name: Mapped[str] = mapped_column(String(150), nullable=False)
    reporter_role: Mapped[str] = mapped_column(String(20), nullable=False)

    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    staff_names: Mapped[str | None] = mapped_column(String(500), nullable=True)
    categories: Mapped[list] = mapped_column(JSONB, nullable=False)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False)
    before: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred: Mapped[str] = mapped_column(Text, nullable=False)
    actions: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_check: Mapped[dict] = mapped_column(JSONB, nullable=False)
    notified: Mapped[list] = mapped_column(JSONB, nullable=False)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="submitted")
    status_by_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    status_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    site: Mapped[Site] = relationship(lazy="selectin")
    notes: Mapped[list[IncidentNote]] = relationship(
        lazy="selectin", order_by=IncidentNote.created_at, cascade="all, delete-orphan",
    )

    @property
    def site_name(self) -> str:
        return self.site.name

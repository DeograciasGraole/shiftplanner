from __future__ import annotations
import uuid
from datetime import date, datetime
from sqlalchemy import Uuid, String, Boolean, Date, DateTime, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


# Un individu suivi dans une maison. Dans l'app on affiche surtout ses initiales.
class Resident(Base):
    __tablename__ = "residents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    site_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("sites.id", ondelete="CASCADE"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    initials: Mapped[str] = mapped_column(String(10), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Ce que l'équipe de la maison doit savoir
    allergies: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    dietary: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    behaviors: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    likes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    medical_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    important_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    site: Mapped["Site"] = relationship(back_populates="residents")

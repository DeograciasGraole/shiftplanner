from __future__ import annotations
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


# Un avantage de l'employeur (assurances, 401(k), congés…), écrit par le bureau dans le panel.
# Le contenu vit dans la base, jamais dans le code : le repo ne contient rien de l'employeur.
class Benefit(Base):
    __tablename__ = "benefits"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(60), nullable=False)
    subtitle: Mapped[str | None] = mapped_column(String(80), nullable=True)
    color: Mapped[str] = mapped_column(String(20), nullable=False, default="coral")
    icon: Mapped[str] = mapped_column(String(20), nullable=False, default="info")
    intro: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Qui y a droit : une ligne par condition
    points: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    # Liens : [{label, url}] ; le premier est le bouton principal
    links: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    contact_email: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

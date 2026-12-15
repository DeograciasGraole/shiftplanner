from __future__ import annotations
import uuid
from datetime import datetime
from sqlalchemy import Uuid, String, Integer, Float, Boolean, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


# Une maison (site) où travaillent les DSP
class Site(Base):
    __tablename__ = "sites"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(80), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Rayon autour de la maison dans lequel on peut pointer (mètres)
    clock_radius_m: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    residents: Mapped[list["Resident"]] = relationship(
        back_populates="site", cascade="all, delete-orphan"
    )

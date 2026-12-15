from __future__ import annotations
import uuid
from sqlalchemy import Uuid, ForeignKey, PrimaryKeyConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


# Maisons supplémentaires d'un employé (floaters, managers de plusieurs maisons).
# La maison principale reste users.site_id.
class UserSite(Base):
    __tablename__ = "user_sites"
    __table_args__ = (PrimaryKeyConstraint("user_id", "site_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    site_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("sites.id", ondelete="CASCADE"), nullable=False
    )

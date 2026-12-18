from __future__ import annotations
import uuid
from datetime import datetime
from sqlalchemy import Uuid, String, DateTime, ForeignKey, CheckConstraint, Index, PrimaryKeyConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

# Deux groupes par maison :
# - house : les DSP de la maison et les managers ;
# - team  : les mêmes, plus HR, nurse et coordinateur de la maison.
CHAT_KINDS = ("house", "team")


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("kind IN ('house','team')", name="ck_chat_messages_kind"),
        Index("ix_chat_messages_group", "site_id", "kind", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("sites.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    sender_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # Nom et rôle au moment de l'envoi : le message reste lisible si le compte change
    sender_name: Mapped[str] = mapped_column(String(150), nullable=False)
    sender_role: Mapped[str] = mapped_column(String(20), nullable=False)
    text: Mapped[str] = mapped_column(String(2000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# Dernière lecture d'un groupe par une personne, pour compter les non lus
class ChatRead(Base):
    __tablename__ = "chat_reads"
    __table_args__ = (
        PrimaryKeyConstraint("user_id", "site_id", "kind"),
        CheckConstraint("kind IN ('house','team')", name="ck_chat_reads_kind"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("sites.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    last_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

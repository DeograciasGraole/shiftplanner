# Messagerie : qui peut lire et écrire dans quel groupe est décidé ici, jamais dans l'app.
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.chat import CHAT_KINDS, ChatMessage, ChatRead
from app.models.sites import Site
from app.models.user import User
from app.models.userSites import UserSite
from app.services.access import MANAGER_ROLES, is_manager, site_ids_for
from app.services.push_service import send_push

# HR, nurse et coordinateur : seulement le groupe « team » des maisons qu'ils suivent
SUPPORT_ROLES = ("hr", "nurse", "coordinator")


def kinds_for(user: User) -> tuple[str, ...]:
    if is_manager(user) or user.role == "employee":
        return CHAT_KINDS
    return ("team",) if user.role in SUPPORT_ROLES else ()


async def _my_sites(db: AsyncSession, user: User) -> list[Site]:
    query = select(Site).where(Site.active.is_(True)).order_by(Site.name)
    allowed = await site_ids_for(db, user)
    if allowed is not None:
        if not allowed:
            return []
        query = query.where(Site.id.in_(allowed))
    return list((await db.execute(query)).scalars())


async def ensure_group_access(db: AsyncSession, user: User, site_id: UUID, kind: str) -> None:
    if kind in kinds_for(user) and any(s.id == site_id for s in await _my_sites(db, user)):
        return
    # Même réponse si la maison n'existe pas : on ne révèle rien
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You're not in this group.")


async def list_groups(db: AsyncSession, user: User) -> list[dict]:
    sites, kinds = await _my_sites(db, user), kinds_for(user)
    if not sites or not kinds:
        return []
    in_groups = and_(ChatMessage.site_id.in_([s.id for s in sites]), ChatMessage.kind.in_(kinds))

    last_query = (
        select(ChatMessage).where(in_groups)
        .ext(distinct_on(ChatMessage.site_id, ChatMessage.kind))
        .order_by(ChatMessage.site_id, ChatMessage.kind, ChatMessage.created_at.desc(), ChatMessage.id.desc())
    )
    last = {(m.site_id, m.kind): m for m in (await db.execute(last_query)).scalars()}

    unread_query = (
        select(ChatMessage.site_id, ChatMessage.kind, func.count())
        .outerjoin(ChatRead, and_(
            ChatRead.user_id == user.id,
            ChatRead.site_id == ChatMessage.site_id,
            ChatRead.kind == ChatMessage.kind,
        ))
        .where(
            in_groups,
            ChatMessage.sender_id.is_distinct_from(user.id),
            or_(ChatRead.last_read_at.is_(None), ChatMessage.created_at > ChatRead.last_read_at),
        )
        .group_by(ChatMessage.site_id, ChatMessage.kind)
    )
    unread = {(site_id, kind): n for site_id, kind, n in (await db.execute(unread_query)).all()}

    return [
        {
            "site_id": s.id, "site_name": s.name, "kind": k,
            "unread": unread.get((s.id, k), 0), "last_message": last.get((s.id, k)),
        }
        for s in sites for k in kinds
    ]


async def list_messages(
    db: AsyncSession, user: User, site_id: UUID, kind: str, before: datetime | None, limit: int,
) -> list[ChatMessage]:
    """Les derniers messages, du plus ancien au plus récent ; [before] remonte dans l'historique."""
    await ensure_group_access(db, user, site_id, kind)
    query = select(ChatMessage).where(ChatMessage.site_id == site_id, ChatMessage.kind == kind)
    if before is not None:
        query = query.where(ChatMessage.created_at < before)
    query = query.order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(limit)
    return list((await db.execute(query)).scalars())[::-1]


async def send_message(db: AsyncSession, user: User, site_id: UUID, kind: str, text: str) -> ChatMessage:
    await ensure_group_access(db, user, site_id, kind)
    message = ChatMessage(
        site_id=site_id, kind=kind, text=text,
        sender_id=user.id, sender_name=user.full_name, sender_role=user.role,
    )
    db.add(message)
    await db.commit()
    await db.refresh(message)
    return message


async def mark_read(db: AsyncSession, user: User, site_id: UUID, kind: str) -> None:
    await ensure_group_access(db, user, site_id, kind)
    values = insert(ChatRead).values(user_id=user.id, site_id=site_id, kind=kind, last_read_at=func.now())
    await db.execute(values.on_conflict_do_update(
        index_elements=["user_id", "site_id", "kind"], set_={"last_read_at": func.now()},
    ))
    await db.commit()


async def list_members(db: AsyncSession, user: User, site_id: UUID, kind: str) -> list[User]:
    await ensure_group_access(db, user, site_id, kind)
    return await _members(db, site_id, kind)


async def notify_members(message: ChatMessage) -> None:
    """Prévient les membres actuels du groupe, sauf l'auteur.

    Le texte n'est pas envoyé : il passerait par Google et peut parler d'un individu.
    """
    async with AsyncSessionLocal() as db:
        site = await db.get(Site, message.site_id)
        ids = [m.id for m in await _members(db, message.site_id, message.kind) if m.id != message.sender_id]
    label = "House team" if message.kind == "house" else "Full team"
    await send_push(
        ids, title=f"{site.name} · {label}", body=f"New message from {message.sender_name}",
        group=f"chats/{message.site_id}/{message.kind}",
    )


async def _members(db: AsyncSession, site_id: UUID, kind: str) -> list[User]:
    roles = ("employee", *SUPPORT_ROLES) if kind == "team" else ("employee",)
    extra = select(UserSite.user_id).where(UserSite.site_id == site_id)
    query = select(User).where(
        User.status == "active",
        or_(
            User.role.in_(MANAGER_ROLES),
            and_(User.role.in_(roles), or_(User.site_id == site_id, User.id.in_(extra))),
        ),
    ).order_by(User.full_name)
    return list((await db.execute(query)).scalars())

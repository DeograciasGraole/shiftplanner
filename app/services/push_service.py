# Notifications push (Firebase Cloud Messaging), pour les téléphones où l'app est fermée.
# Sans FIREBASE_CREDENTIALS dans .env, rien n'est envoyé et le reste fonctionne normalement.
import asyncio
import logging
from functools import lru_cache
from uuid import UUID

import httpx
from google.auth.transport.requests import Request
from google.oauth2 import service_account
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.devices_tokens import DeviceToken

logger = logging.getLogger(__name__)
_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"


async def register_device(db: AsyncSession, user_id: UUID, token: str) -> None:
    values = insert(DeviceToken).values(token=token, user_id=user_id)
    await db.execute(values.on_conflict_do_update(
        index_elements=["token"], set_={"user_id": user_id, "updated_at": func.now()},
    ))
    await db.commit()


@lru_cache
def _credentials() -> service_account.Credentials:
    return service_account.Credentials.from_service_account_file(settings.firebase_credentials, scopes=[_SCOPE])


def _access() -> tuple[str, str]:
    """Projet Firebase et jeton d'accès (renouvelé quand il expire)."""
    creds = _credentials()
    if not creds.valid:
        creds.refresh(Request())
    return creds.project_id, creds.token


async def _send(client: httpx.AsyncClient, url: str, token: str, title: str, body: str, group: str, channel: str) -> bool:
    """Envoie à un téléphone ; False si l'app n'y est plus installée."""
    res = await client.post(url, json={"message": {
        "token": token,
        "notification": {"title": title, "body": body},
        "data": {"group": group},
        # Même tag par groupe : la nouvelle notification remplace la précédente
        "android": {"priority": "HIGH", "notification": {"channel_id": channel, "tag": group}},
    }})
    if res.status_code == 404:
        return False
    if res.is_error:
        logger.warning("Push refused (%s): %s", res.status_code, res.text[:300])
    return True


async def send_push(user_ids: list[UUID], title: str, body: str, group: str, channel: str = "messages") -> None:
    if not settings.firebase_credentials or not user_ids:
        return
    try:
        async with AsyncSessionLocal() as db:
            query = select(DeviceToken.token).where(DeviceToken.user_id.in_(user_ids))
            tokens = list((await db.execute(query)).scalars())
        if not tokens:
            return
        project, access = await asyncio.to_thread(_access)
        url = f"https://fcm.googleapis.com/v1/projects/{project}/messages:send"
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer {access}"}, timeout=10) as client:
            results = await asyncio.gather(
                *(_send(client, url, t, title, body, group, channel) for t in tokens), return_exceptions=True,
            )
        for error in (r for r in results if isinstance(r, Exception)):
            logger.warning("Push failed: %r", error)
        gone = [t for t, ok in zip(tokens, results) if ok is False]
        if gone:
            async with AsyncSessionLocal() as db:
                await db.execute(delete(DeviceToken).where(DeviceToken.token.in_(gone)))
                await db.commit()
    except Exception:
        # Le message est déjà enregistré : une panne de notification ne doit rien casser
        logger.exception("Push notifications could not be sent")

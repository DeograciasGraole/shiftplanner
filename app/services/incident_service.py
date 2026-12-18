# Incidents : le staff d'une maison envoie et relit ses rapports, les managers suivent tout.
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.incidentNotes import IncidentNote
from app.models.incidents import Incident
from app.models.resident import Resident
from app.models.user import User
from app.schema.incident import IncidentCreate, IncidentResponse
from app.services.access import MANAGER_ROLES, ensure_site_access, is_manager, site_ids_for
from app.services.push_service import send_push

# Nouveau → En cours → Fermé, et un manager peut rouvrir
NEXT_STATUS = {"submitted": "in_review", "in_review": "closed", "closed": "in_review"}


def _for(user: User, incident: Incident) -> IncidentResponse:
    """Les notes de suivi sont entre managers : le DSP voit seulement le statut."""
    res = IncidentResponse.model_validate(incident)
    if not is_manager(user):
        res.notes = []
    return res


async def _get(db: AsyncSession, user: User, incident_id: UUID, lock: bool = False) -> Incident:
    query = select(Incident).where(Incident.id == incident_id).execution_options(populate_existing=True)
    if lock:
        query = query.with_for_update()
    incident = (await db.execute(query)).scalar_one_or_none()
    if incident is not None and not is_manager(user):
        allowed = await site_ids_for(db, user)
        if incident.reporter_id != user.id or incident.site_id not in allowed:
            incident = None  # même réponse que s'il n'existait pas
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")
    return incident


async def create_incident(db: AsyncSession, user: User, data: IncidentCreate) -> IncidentResponse:
    await ensure_site_access(db, user, data.site_id)
    now = datetime.now(UTC)
    if data.occurred_at > now + timedelta(minutes=5):
        raise HTTPException(status_code=422, detail="The incident can't be in the future.")
    if data.occurred_at < now - timedelta(days=31):
        raise HTTPException(status_code=422, detail="This incident is more than 30 days old. Talk to your manager.")
    individual = data.individual
    if data.resident_id is not None:
        resident = await db.get(Resident, data.resident_id)
        if resident is None or resident.site_id != data.site_id:
            raise HTTPException(status_code=422, detail="This individual isn't in this house.")
        individual = resident.initials
    fields = data.model_dump(mode="json", include={"categories", "details", "body_check", "notified"})
    incident = Incident(
        **data.model_dump(include={"site_id", "resident_id", "occurred_at", "location", "staff_names", "before", "occurred", "actions"}),
        **fields, individual=individual,
        reporter_id=user.id, reporter_name=user.full_name, reporter_role=user.role,
    )
    db.add(incident)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return _for(user, await _get(db, user, incident.id))


async def list_incidents(db: AsyncSession, user: User) -> list[IncidentResponse]:
    query = select(Incident).order_by(Incident.created_at.desc()).limit(200)
    if not is_manager(user):
        allowed = await site_ids_for(db, user)
        query = query.where(Incident.reporter_id == user.id, Incident.site_id.in_(allowed))
    return [_for(user, i) for i in (await db.execute(query)).scalars()]


async def get_incident(db: AsyncSession, user: User, incident_id: UUID) -> IncidentResponse:
    return _for(user, await _get(db, user, incident_id))


async def change_status(db: AsyncSession, manager: User, incident_id: UUID, new_status: str) -> IncidentResponse:
    incident = await _get(db, manager, incident_id, lock=True)
    if NEXT_STATUS[incident.status] != new_status:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Someone already updated this incident. Refresh and try again.")
    incident.status = new_status
    incident.status_by_name = manager.full_name
    incident.status_at = func.now()
    await db.commit()
    return _for(manager, await _get(db, manager, incident_id))


async def add_note(db: AsyncSession, manager: User, incident_id: UUID, text: str) -> IncidentResponse:
    await _get(db, manager, incident_id)
    db.add(IncidentNote(incident_id=incident_id, author_id=manager.id, author_name=manager.full_name, text=text))
    await db.commit()
    return _for(manager, await _get(db, manager, incident_id))


# Les notifications ne disent jamais ce qui s'est passé ni à qui : elles passent par Google.

async def notify_managers(incident: IncidentResponse) -> None:
    async with AsyncSessionLocal() as db:
        query = select(User.id).where(
            User.role.in_(MANAGER_ROLES), User.status == "active", User.id != incident.reporter_id,
        )
        ids = list((await db.execute(query)).scalars())
    await send_push(
        ids, title=f"{incident.site_name} · New incident", body=f"Reported by {incident.reporter_name}",
        group=f"incidents/{incident.id}", channel="incidents",
    )


async def notify_reporter(incident: IncidentResponse, manager_id: UUID) -> None:
    if incident.reporter_id is None or incident.reporter_id == manager_id:
        return
    async with AsyncSessionLocal() as db:
        reporter = await db.get(User, incident.reporter_id)
        if reporter is None or reporter.status != "active":
            return
        allowed = await site_ids_for(db, reporter)
        if allowed is not None and incident.site_id not in allowed:
            return
    label = "is closed" if incident.status == "closed" else "is in review"
    await send_push(
        [incident.reporter_id], title=f"{incident.site_name} · Incident report", body=f"Your report {label}",
        group=f"incidents/{incident.id}", channel="incidents",
    )

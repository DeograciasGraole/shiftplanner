# Pointage : à la maison, heure du serveur, un seul shift en cours, note obligatoire, 24 h au plus
from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from app.core.database import AsyncSessionLocal
from app.models.shifts import Shift
from tests.conftest import make_user, token_for

HOUSE = {"latitude": 42.9500, "longitude": -71.5000}
FAR = {"latitude": 43.0500, "longitude": -71.5000}  # ~11 km


async def setup(client):
    await make_user("MGR-1", "manager")
    m = await token_for(client, "MGR-1")
    site = (await client.post("/api/v1/sites", json={"name": "Amherst House", **HOUSE}, headers=m)).json()
    await make_user("DSP-1", "employee", site["id"], full_name="Alex Patel")
    return m, site, await token_for(client, "DSP-1")


async def test_clock_in_and_out(client):
    m, site, e = await setup(client)
    assert (await client.get("/api/v1/shifts/active", headers=e)).json() is None

    res = await client.post("/api/v1/shifts/clock-in", json=FAR, headers=e)
    assert res.status_code == 422 and "m from Amherst House" in res.json()["detail"]
    assert (await client.post("/api/v1/shifts/clock-in", json={}, headers=e)).status_code == 422

    res = await client.post("/api/v1/shifts/clock-in", json=HOUSE, headers=e)
    assert res.status_code == 201
    shift = res.json()
    assert shift["status"] == "active" and shift["site_id"] == site["id"]
    assert (await client.post("/api/v1/shifts/clock-in", json=HOUSE, headers=e)).status_code == 409
    assert (await client.get("/api/v1/shifts/active", headers=e)).json()["id"] == shift["id"]

    out = f"/api/v1/shifts/{shift['id']}/clock-out"
    assert (await client.post(out, json={**HOUSE, "note": ""}, headers=e)).status_code == 422
    assert (await client.post(out, json={**HOUSE, "note": "   "}, headers=e)).status_code == 422
    res = await client.post(out, json={**HOUSE, "note": "Quiet day, CD ate well."}, headers=e)
    assert res.status_code == 200
    done = res.json()
    assert done["status"] == "completed" and done["approval_status"] == "pending"
    assert float(done["hours_worked"]) < 0.1
    assert (await client.post(out, json={**HOUSE, "note": "again"}, headers=e)).status_code == 409

    today = datetime.now(UTC).date()
    week = {"start": (today - timedelta(days=1)).isoformat(), "end": (today + timedelta(days=1)).isoformat()}
    assert len((await client.get("/api/v1/shifts/me", params=week, headers=e)).json()) == 1
    assert len((await client.get("/api/v1/shifts", params=week, headers=m)).json()) == 1
    assert (await client.get("/api/v1/shifts", params=week, headers=e)).status_code == 403


async def test_no_clock_out_after_24_hours(client):
    _, _, e = await setup(client)
    shift = (await client.post("/api/v1/shifts/clock-in", json=HOUSE, headers=e)).json()
    async with AsyncSessionLocal() as s:
        await s.execute(update(Shift).where(Shift.id == shift["id"]).values(clock_in_at=datetime.now(UTC) - timedelta(hours=25)))
        await s.commit()
    res = await client.post(f"/api/v1/shifts/{shift['id']}/clock-out", json={**HOUSE, "note": "late"}, headers=e)
    assert res.status_code == 422 and "24 hours" in res.json()["detail"]


async def test_someone_else_cannot_clock_me_out(client):
    _, site, e = await setup(client)
    await make_user("DSP-2", "employee", site["id"])
    other = await token_for(client, "DSP-2")
    shift = (await client.post("/api/v1/shifts/clock-in", json=HOUSE, headers=e)).json()
    res = await client.post(f"/api/v1/shifts/{shift['id']}/clock-out", json={**HOUSE, "note": "x"}, headers=other)
    assert res.status_code == 404


async def test_arrival_time_adjustment(client):
    _, _, e = await setup(client)
    now = datetime.now(UTC)
    too_far = {**HOUSE, "adjustment": {"requested_clock_in_at": (now - timedelta(minutes=90)).isoformat(), "reason": "Forgot"}}
    assert (await client.post("/api/v1/shifts/clock-in", json=too_far, headers=e)).status_code == 422
    ok = {**HOUSE, "adjustment": {"requested_clock_in_at": (now - timedelta(minutes=20)).isoformat(), "reason": "Coworker waited for me", "coworker": "Jordan"}}
    shift = (await client.post("/api/v1/shifts/clock-in", json=ok, headers=e)).json()
    assert shift["adjust_status"] == "pending" and shift["adjust_coworker"] == "Jordan"


async def test_clock_in_links_todays_scheduled_shift(client):
    m, site, e = await setup(client)
    now = datetime.now(UTC)
    local = now.astimezone(__import__("zoneinfo").ZoneInfo("America/New_York"))
    body = {
        "site_id": site["id"], "date": local.date().isoformat(), "shift_type": "day",
        "start_time": local.strftime("%H:%M"), "end_time": (local + timedelta(hours=8)).strftime("%H:%M"),
        "employee_id": "DSP-1",
    }
    sid = (await client.post("/api/v1/schedules", json=body, headers=m)).json()["id"]
    shift = (await client.post("/api/v1/shifts/clock-in", json=HOUSE, headers=e)).json()
    assert shift["schedule_id"] == sid


async def test_cannot_clock_in_more_than_3_hours_early(client):
    m, site, e = await setup(client)
    local = datetime.now(UTC).astimezone(__import__("zoneinfo").ZoneInfo("America/New_York"))
    tomorrow = local + timedelta(days=1)
    body = {
        "site_id": site["id"], "date": tomorrow.date().isoformat(), "shift_type": "day",
        "start_time": tomorrow.strftime("%H:%M"), "end_time": (tomorrow + timedelta(hours=8)).strftime("%H:%M"),
        "employee_id": "DSP-1",
    }
    sid = (await client.post("/api/v1/schedules", json=body, headers=m)).json()["id"]
    res = await client.post("/api/v1/shifts/clock-in", json={"schedule_id": sid, **HOUSE}, headers=e)
    assert res.status_code == 422 and res.json()["detail"].startswith("Clock in opens at")

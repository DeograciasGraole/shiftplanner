# Clock out oublié : rappel à 15 min, arrêt à 30 min à l'heure de fin, puis la note du DSP
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import update

from app.core.database import AsyncSessionLocal
from app.models.schedules import Schedule
from app.models.shifts import Shift
from app.services.clock_watch import check_forgotten
from tests.conftest import make_user, token_for

HOUSE = {"latitude": 42.9500, "longitude": -71.5000}


async def setup(client, n):
    await make_user(f"MGR-W{n}", "manager")
    m = await token_for(client, f"MGR-W{n}")
    site = (await client.post("/api/v1/sites", json={"name": f"Watch House {n}", **HOUSE}, headers=m)).json()
    await make_user(f"DSP-W{n}", "employee", site["id"], full_name="Sam Lee")
    e = await token_for(client, f"DSP-W{n}")
    shift = (await client.post("/api/v1/shifts/clock-in", json=HOUSE, headers=e)).json()
    return m, site, e, shift


async def place(shift_id, clock_in, end=None, site_id=None):
    """Recule l'arrivée et, si on donne une fin, rattache un shift du planning."""
    async with AsyncSessionLocal() as s:
        values = {"clock_in_at": clock_in}
        if end:
            sched = Schedule(site_id=site_id, date=date.today(), shift_type="day", start_at=clock_in, end_at=end)
            s.add(sched)
            await s.flush()
            values["schedule_id"] = sched.id
        await s.execute(update(Shift).where(Shift.id == shift_id).values(**values))
        await s.commit()


async def watch(now):
    async with AsyncSessionLocal() as s:
        return await check_forgotten(s, now)


async def test_reminder_then_stop_at_the_scheduled_end(client):
    m, site, e, shift = await setup(client, 1)
    end = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=5)
    await place(shift["id"], end - timedelta(hours=8), end, site["id"])

    assert await watch(end + timedelta(minutes=10)) == (0, 0)  # trop tôt
    assert await watch(end + timedelta(minutes=16)) == (1, 0)  # rappel
    assert await watch(end + timedelta(minutes=20)) == (0, 0)  # un seul rappel
    assert (await client.get("/api/v1/shifts/active", headers=e)).json()["id"] == shift["id"]

    assert await watch(end + timedelta(minutes=31)) == (0, 1)  # arrêt
    assert (await client.get("/api/v1/shifts/active", headers=e)).json() is None
    waiting = (await client.get("/api/v1/shifts/forgotten", headers=e)).json()
    assert [w["id"] for w in waiting] == [shift["id"]]
    w = waiting[0]
    assert w["auto_stopped"] and w["status"] == "completed" and w["note"] is None
    # Le temps s'arrête à la fin du shift, pas au moment de l'arrêt
    assert datetime.fromisoformat(w["clock_out_at"]) == end and float(w["hours_worked"]) == 8.0


async def test_unscheduled_shift_stops_after_12_hours(client):
    m, site, e, shift = await setup(client, 2)
    start = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=13)
    await place(shift["id"], start)
    assert await watch(start + timedelta(hours=12, minutes=20)) == (1, 0)
    assert await watch(start + timedelta(hours=12, minutes=30)) == (0, 1)
    w = (await client.get("/api/v1/shifts/forgotten", headers=e)).json()[0]
    assert float(w["hours_worked"]) == 12.0


async def test_note_and_real_departure_time(client):
    m, site, e, shift = await setup(client, 3)
    end = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=1)
    await place(shift["id"], end - timedelta(hours=8), end, site["id"])
    await watch(end + timedelta(minutes=31))

    url = f"/api/v1/shifts/{shift['id']}/forgotten-note"
    await make_user("DSP-W3b", "employee", site["id"])
    assert (await client.post(url, json={"note": "Hi"}, headers=await token_for(client, "DSP-W3b"))).status_code == 404
    assert (await client.post(url, json={"note": "  "}, headers=e)).status_code == 422
    late = {"requested_clock_out_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(), "reason": "Stayed late"}
    assert (await client.post(url, json={"note": "Ok", "adjustment": late}, headers=e)).status_code == 422

    real = end + timedelta(minutes=20)
    res = await client.post(url, json={
        "note": "Quiet evening, AB slept well.",
        "adjustment": {"requested_clock_out_at": real.isoformat(), "reason": "Waited for the night staff"},
    }, headers=e)
    assert res.status_code == 200
    body = res.json()
    assert body["note"] == "Quiet evening, AB slept well." and body["out_adjust_status"] == "pending"
    # Les heures payées restent à la fin du shift tant que le manager n'a pas approuvé
    assert float(body["hours_worked"]) == 8.0
    assert (await client.get("/api/v1/shifts/forgotten", headers=e)).json() == []
    assert (await client.post(url, json={"note": "Again"}, headers=e)).status_code == 409

    # Le manager voit la demande de correction
    corrections = (await client.get("/api/v1/shifts/corrections", headers=m)).json()
    assert any(c["id"] == shift["id"] and c["auto_stopped"] for c in corrections)


async def test_normal_clock_out_has_no_note_to_add(client):
    m, site, e, shift = await setup(client, 4)
    await client.post(f"/api/v1/shifts/{shift['id']}/clock-out", json={**HOUSE, "note": "Done."}, headers=e)
    assert await watch(datetime.now(UTC) + timedelta(hours=13)) == (0, 0)
    assert (await client.get("/api/v1/shifts/forgotten", headers=e)).json() == []
    res = await client.post(f"/api/v1/shifts/{shift['id']}/forgotten-note", json={"note": "x"}, headers=e)
    assert res.status_code == 409

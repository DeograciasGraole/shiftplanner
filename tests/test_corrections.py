# Corrections d'heure (arrivée, départ) approuvées par le manager, et clock in manqués
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import update

from app.core.database import AsyncSessionLocal
from app.models.shifts import Shift
from tests.conftest import make_user, token_for
from tests.test_shifts import HOUSE, setup

NY = ZoneInfo("America/New_York")


async def schedule_from(client, m, site, start, hours=8):
    """Shift du planning pour DSP-1, qui commence à `start` (UTC)."""
    local = start.astimezone(NY)
    end = local + timedelta(hours=hours)
    body = {
        "site_id": site["id"], "date": local.date().isoformat(), "shift_type": "day",
        "start_time": local.strftime("%H:%M"), "end_time": end.strftime("%H:%M"), "employee_id": "DSP-1",
    }
    res = await client.post("/api/v1/schedules", json=body, headers=m)
    assert res.status_code == 201, res.text
    return res.json()


async def test_late_arrival_correction_is_approved_by_manager(client):
    m, site, e = await setup(client)
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    sched = await schedule_from(client, m, site, now - timedelta(minutes=30))
    start = datetime.fromisoformat(sched["start_at"])

    # Pas avant le début prévu du shift
    too_early = {"requested_clock_in_at": (start - timedelta(minutes=5)).isoformat(), "reason": "Forgot to clock in"}
    res = await client.post("/api/v1/shifts/clock-in", json={"schedule_id": sched["id"], "adjustment": too_early, **HOUSE}, headers=e)
    assert res.status_code == 422 and "start of your shift" in res.json()["detail"]

    ok = {"requested_clock_in_at": (start + timedelta(minutes=2)).isoformat(), "reason": "Forgot to clock in", "coworker": "Sam"}
    shift = (await client.post("/api/v1/shifts/clock-in", json={"schedule_id": sched["id"], "adjustment": ok, **HOUSE}, headers=e)).json()
    assert shift["adjust_status"] == "pending"

    pending = (await client.get("/api/v1/shifts/corrections", headers=m)).json()
    assert [p["id"] for p in pending] == [shift["id"]]
    assert pending[0]["staff_name"] == "Alex Patel" and pending[0]["scheduled_start_at"] is not None

    # Un DSP ne peut pas approuver
    res = await client.post(f"/api/v1/shifts/{shift['id']}/correction", json={"approve": True}, headers=e)
    assert res.status_code == 403
    done = (await client.post(f"/api/v1/shifts/{shift['id']}/correction", json={"approve": True}, headers=m)).json()
    assert done["adjust_status"] == "approved"

    out = (await client.post(f"/api/v1/shifts/{shift['id']}/clock-out", json={"note": "All good", **HOUSE}, headers=e)).json()
    # Payé depuis l'heure corrigée (~28 min), pas depuis le vrai clock in (~0 min)
    assert 0.4 <= float(out["hours_worked"]) <= 0.5
    assert (await client.get("/api/v1/shifts/corrections", headers=m)).json() == []


async def test_forgotten_clock_out_correction(client):
    m, site, e = await setup(client)
    shift = (await client.post("/api/v1/shifts/clock-in", json=HOUSE, headers=e)).json()
    async with AsyncSessionLocal() as db:
        await db.execute(update(Shift).where(Shift.id == shift["id"]).values(clock_in_at=datetime.now(UTC) - timedelta(hours=3)))
        await db.commit()

    left = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    future = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    body = {"note": "Shift went fine", **HOUSE}
    res = await client.post(f"/api/v1/shifts/{shift['id']}/clock-out", json={**body, "adjustment": {"requested_clock_out_at": future, "reason": "Forgot"}}, headers=e)
    assert res.status_code == 422
    out = (await client.post(f"/api/v1/shifts/{shift['id']}/clock-out", json={**body, "adjustment": {"requested_clock_out_at": left, "reason": "Forgot to clock out"}}, headers=e)).json()
    assert out["out_adjust_status"] == "pending" and 2.9 <= float(out["hours_worked"]) <= 3.1

    # Refus sans raison : non ; avec raison : les heures restent celles du vrai pointage
    res = await client.post(f"/api/v1/shifts/{shift['id']}/correction", json={"approve": False}, headers=m)
    assert res.status_code == 422
    done = (await client.post(f"/api/v1/shifts/{shift['id']}/correction", json={"approve": False, "note": "Camera shows 9 PM"}, headers=m)).json()
    assert done["out_adjust_status"] == "rejected" and done["adjust_manager_note"] == "Camera shows 9 PM"
    assert 2.9 <= float(done["hours_worked"]) <= 3.1


async def test_manager_cannot_approve_own_time(client):
    m, site, e = await setup(client)
    await make_user("MGR-2", "manager", site["id"], full_name="Morgan Lee")
    m2 = await token_for(client, "MGR-2")
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    local = (now - timedelta(minutes=30)).astimezone(NY)
    body = {
        "site_id": site["id"], "date": local.date().isoformat(), "shift_type": "day",
        "start_time": local.strftime("%H:%M"), "end_time": (local + timedelta(hours=8)).strftime("%H:%M"), "employee_id": "MGR-2",
    }
    sched = (await client.post("/api/v1/schedules", json=body, headers=m)).json()
    adj = {"requested_clock_in_at": (datetime.fromisoformat(sched["start_at"]) + timedelta(minutes=1)).isoformat(), "reason": "Forgot"}
    shift = (await client.post("/api/v1/shifts/clock-in", json={"schedule_id": sched["id"], "adjustment": adj, **HOUSE}, headers=m2)).json()
    assert (await client.get("/api/v1/shifts/corrections", headers=m2)).json() == []
    res = await client.post(f"/api/v1/shifts/{shift['id']}/correction", json={"approve": True}, headers=m2)
    assert res.status_code == 403


async def test_missed_clock_in_list(client):
    m, site, e = await setup(client)
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    sched = await schedule_from(client, m, site, now - timedelta(minutes=20))
    assert (await client.get("/api/v1/shifts/missed", headers=e)).status_code == 403
    missed = (await client.get("/api/v1/shifts/missed", headers=m)).json()
    assert [x["schedule_id"] for x in missed] == [sched["id"]]
    assert missed[0]["staff_name"] == "Alex Patel" and missed[0]["minutes_late"] >= 19

    await client.post("/api/v1/shifts/clock-in", json={"schedule_id": sched["id"], **HOUSE}, headers=e)
    assert (await client.get("/api/v1/shifts/missed", headers=m)).json() == []

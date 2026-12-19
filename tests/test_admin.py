# Admin panel : l'équipe et ses heures sont pour les managers, le taux d'un manager reste privé
from datetime import datetime
from decimal import Decimal

from sqlalchemy import update

from app.core.database import AsyncSessionLocal
from app.models.user import User
from tests.conftest import make_user, token_for
from tests.test_pay import work

PERIOD = {"day": "2026-12-01"}


async def setup(client):
    await make_user("MGR-1", "manager", full_name="Mona")
    other = await make_user("MGR-2", "manager", full_name="Max")
    m = await token_for(client, "MGR-1")
    a, b = [(await client.post("/api/v1/sites", json={"name": n}, headers=m)).json()["id"] for n in ("Amherst House", "Bedford House")]
    ana = await make_user("DSP-A", "employee", a, full_name="Ana")
    await make_user("RN-1", "nurse", a, full_name="Nora")
    async with AsyncSessionLocal() as s:
        await s.execute(update(User).where(User.id.in_([ana.id, other.id])).values(hourly_rate=Decimal("20")))
        await s.commit()
    return m, a, b, ana, other


async def test_team_hours(client):
    m, a, b, ana, other = await setup(client)
    for d in (1, 2, 3, 4):
        await work(ana, a, datetime(2026, 12, d, 7), 11)
    await work(other, b, datetime(2026, 12, 1, 7), 8)

    res = await client.get("/api/v1/pay/team", params=PERIOD, headers=m)
    assert res.status_code == 200, res.text
    rows = {r["full_name"]: r for r in res.json()["rows"]}
    assert set(rows) == {"Ana", "Max", "Mona", "Nora"}
    assert (float(rows["Ana"]["regular"]), float(rows["Ana"]["overtime"]), float(rows["Ana"]["gross"])) == (40, 4, 920)
    assert float(rows["Max"]["total"]) == 8 and rows["Max"]["hourly_rate"] is None and rows["Max"]["gross"] is None

    detail = (await client.get("/api/v1/pay/staff/DSP-A", params=PERIOD, headers=m)).json()
    assert float(detail["total"]) == 44 and len(detail["shifts"]) == 4
    assert (await client.get("/api/v1/pay/staff/MGR-2", params=PERIOD, headers=m)).json()["pay"] is None
    assert (await client.get("/api/v1/pay/staff/NOPE", headers=m)).status_code == 404

    e = await token_for(client, "DSP-A")
    for url in ("/api/v1/pay/team", "/api/v1/pay/staff/DSP-A", "/api/v1/team"):
        assert (await client.get(url, headers=e)).status_code == 403


async def test_team_list_and_edits(client):
    m, a, b, ana, other = await setup(client)
    await client.post(f"/api/v1/sites/{b}/staff", json={"employee_id": "DSP-A"}, headers=m)
    team = {t["full_name"]: t for t in (await client.get("/api/v1/team", headers=m)).json()}
    assert team["Ana"]["extra_site_ids"] == [b] and team["Ana"]["can_edit"] is True
    assert float(team["Ana"]["hourly_rate"]) == 20
    assert team["Max"]["can_edit"] is False and team["Max"]["hourly_rate"] is None

    url = "/api/v1/employees/RN-1"
    res = await client.patch(url, json={"hourly_rate": "31.50"}, headers=m)
    assert res.status_code == 200 and float(res.json()["hourly_rate"]) == 31.5
    assert (await client.get(url, headers=m)).json()["employee"]["full_name"] == "Nora"
    assert (await client.patch(url, json={"email": "dsp-a@example.org"}, headers=m)).status_code == 409
    assert (await client.patch(url, json={"hourly_rate": -1}, headers=m)).status_code == 422
    assert (await client.patch("/api/v1/employees/MGR-2", json={"hourly_rate": "99"}, headers=m)).status_code == 404

    assert (await client.patch(f"{url}/status", json={"status": "boss"}, headers=m)).status_code == 422
    assert (await client.patch(f"{url}/status", json={"status": "inactive"}, headers=m)).json()["status"] == "inactive"


async def test_panel_page(client):
    res = await client.get("/admin/")
    assert res.status_code == 200 and "frame-ancestors 'none'" in res.headers["content-security-policy"]
    assert (await client.get("/admin/../.env")).status_code == 404


async def test_manager_ends_and_corrects_a_shift(client):
    m, a, b, ana, other = await setup(client)
    await work(ana, a, datetime(2026, 12, 1, 7), None)
    e = await token_for(client, "DSP-A")
    shift = (await client.get("/api/v1/shifts/active", headers=e)).json()
    url = f"/api/v1/shifts/{shift['id']}/times"
    body = {"clock_out_at": "2026-12-01T15:30:00", "reason": "Forgot to clock out"}

    assert (await client.post(url, json=body, headers=e)).status_code == 403
    for bad in ("2026-12-01T06:00:00", "2026-12-02T07:30:00", "2099-01-01T00:00:00"):
        assert (await client.post(url, json={**body, "clock_out_at": bad}, headers=m)).status_code == 422
    res = await client.post(url, json=body, headers=m)
    assert res.status_code == 200 and float(res.json()["hours_worked"]) == 8.5
    assert res.json()["status"] == "completed" and res.json()["adjust_manager_note"] == "Hours set by Mona"
    assert (await client.get("/api/v1/shifts/active", headers=e)).json() is None

    # Corrigé ensuite : les heures payées changent, le pointage d'origine reste
    s = (await client.post(url, json={"clock_in_at": "2026-12-01T06:30:00", "clock_out_at": "2026-12-01T14:30:00", "reason": "Wrong time"}, headers=m)).json()
    assert float(s["hours_worked"]) == 8 and s["clock_in_at"] == shift["clock_in_at"]
    s = (await client.post(url, json={"clock_out_at": "2026-12-01T15:00:00", "reason": "Wrong time"}, headers=m)).json()
    assert float(s["hours_worked"]) == 8.5


async def test_hours_approval(client):
    m, a, b, ana, other = await setup(client)
    for d in (1, 2):
        await work(ana, a, datetime(2026, 12, d, 7), 8)
    await work(ana, a, datetime(2026, 12, 3, 7), None)
    e = await token_for(client, "DSP-A")
    ids = [s["id"] for s in (await client.get("/api/v1/shifts", params={"start": "2026-12-01", "end": "2026-12-03"}, headers=m)).json()]
    url = "/api/v1/shifts/approvals"
    assert (await client.post(url, json={"shift_ids": ids, "approve": True}, headers=e)).status_code == 403
    assert (await client.post(url, json={"shift_ids": ids, "approve": True}, headers=m)).json() == {"updated": 2, "skipped": 1}
    first = next(s for s in (await client.get("/api/v1/shifts/me", params={"start": "2026-12-01", "end": "2026-12-01"}, headers=e)).json())
    assert first["approval_status"] == "approved"
    assert (await client.post(url, json={"shift_ids": [first["id"]], "approve": False}, headers=m)).json()["updated"] == 1
    pay = (await client.get("/api/v1/pay/staff/DSP-A", params=PERIOD, headers=m)).json()
    assert float(pay["regular"]) == 8  # refusé : pas payé

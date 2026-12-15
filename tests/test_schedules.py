# Planning : lecture par maison, open shifts demandés puis validés, import Excel
from datetime import UTC, date, datetime, timedelta
from io import BytesIO

from openpyxl import Workbook

from tests.conftest import make_user, token_for


async def setup(client):
    await make_user("MGR-1", "manager")
    m = await token_for(client, "MGR-1")
    amherst = (await client.post("/api/v1/sites", json={"name": "Amherst House"}, headers=m)).json()
    bridge = (await client.post("/api/v1/sites", json={"name": "Bridge House"}, headers=m)).json()
    await make_user("DSP-1", "employee", amherst["id"], full_name="Alex Patel")
    await make_user("DSP-2", "employee", amherst["id"], full_name="Jordan Lee")
    return m, amherst, bridge


async def test_schedule_by_house_and_mine(client):
    m, amherst, bridge = await setup(client)
    day = date(2026, 12, 21)
    body = {"site_id": amherst["id"], "date": day.isoformat(), "shift_type": "overnight", "employee_id": "DSP-1", "individual": "CD"}
    res = await client.post("/api/v1/schedules", json=body, headers=m)
    assert res.status_code == 201
    s = res.json()
    assert s["staff_name"] == "Alex Patel"
    # 11 PM → 7 AM le lendemain, heure de New York
    start, end = datetime.fromisoformat(s["start_at"]), datetime.fromisoformat(s["end_at"])
    assert start == datetime(2026, 12, 22, 4, tzinfo=UTC) and end == datetime(2026, 12, 22, 12, tzinfo=UTC)
    await client.post("/api/v1/schedules", json={"site_id": bridge["id"], "date": day.isoformat(), "shift_type": "day", "staff_name": "Chris"}, headers=m)

    e = await token_for(client, "DSP-1")
    week = {"start": "2026-12-21", "end": "2026-12-27"}
    assert len((await client.get("/api/v1/schedules", params=week, headers=e)).json()) == 1
    assert (await client.get("/api/v1/schedules", params={**week, "site_id": bridge["id"]}, headers=e)).status_code == 403
    assert len((await client.get("/api/v1/schedules", params=week, headers=m)).json()) == 2
    mine = (await client.get("/api/v1/schedules/me", params=week, headers=e)).json()
    assert [x["individual"] for x in mine] == ["CD"]
    assert (await client.get("/api/v1/schedules", params={"start": "2026-01-01", "end": "2026-12-31"}, headers=m)).status_code == 422
    assert (await client.post("/api/v1/schedules", json=body, headers=e)).status_code == 403


async def test_open_shift_claim_flow(client):
    m, amherst, _ = await setup(client)
    day = (date.today() + timedelta(days=3)).isoformat()
    sid = (await client.post("/api/v1/schedules", json={"site_id": amherst["id"], "date": day, "shift_type": "evening", "is_open": True}, headers=m)).json()["id"]
    e1, e2 = await token_for(client, "DSP-1"), await token_for(client, "DSP-2")

    res = await client.post(f"/api/v1/schedules/{sid}/claim", headers=e1)
    assert res.status_code == 200 and res.json()["claim_status"] == "pending"
    assert (await client.post(f"/api/v1/schedules/{sid}/claim", headers=e2)).status_code == 409
    assert (await client.delete(f"/api/v1/schedules/{sid}/claim", headers=e2)).status_code == 409
    assert (await client.post(f"/api/v1/schedules/{sid}/claim/decision", json={"approve": True}, headers=e1)).status_code == 403

    res = await client.post(f"/api/v1/schedules/{sid}/claim/decision", json={"approve": True}, headers=m)
    s = res.json()
    assert s["is_open"] is False and s["staff_name"] == "Alex Patel" and s["claim_status"] == "approved"
    actions = [h["action"] for h in (await client.get(f"/api/v1/schedules/{sid}/history", headers=e1)).json()]
    assert actions == ["created", "claimed", "claim_approved"]
    assert (await client.post(f"/api/v1/schedules/{sid}/claim", headers=e2)).status_code == 409


def workbook(week_start: date, names: list[str]) -> bytes:
    """Petit classeur au format « NH Schedules » : une feuille AMHERST, un bloc 7-3 fusionné."""
    wb = Workbook()
    ws = wb.active
    ws.title = "AMHERST"
    ws.append(["", "", "Week of"] + [f"{(week_start + timedelta(days=i)).month}/{(week_start + timedelta(days=i)).day}" for i in range(7)])
    ws.append(["", "", "INDIVIDUAL", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])
    ws.append(["7-3", "", "CD"] + names)
    ws.append(["", "", "JS", "Open", "", "", "", "", "", "Blocked"])
    ws.merge_cells("A3:A4")
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def test_excel_import_replaces_the_house_schedule(client):
    m, amherst, _ = await setup(client)
    week = date(2026, 12, 21)
    data = workbook(week, ["Alex", "Jordan", "Alex, Jordan", "Chris", "", "Alex", "Off"])
    files = {"file": ("schedule.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}

    res = await client.post("/api/v1/schedules/import", files=files, headers=m)
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["imported"] == 7  # 6 shifts avec un nom (« Off » n'en est pas un) + 1 open
    sheet = out["sheets"][0]
    assert sheet["site_name"] == "Amherst House" and sheet["linked_to_accounts"] == 5 and sheet["replaced"] == 0

    rows = (await client.get("/api/v1/schedules", params={"start": "2026-12-21", "end": "2026-12-27"}, headers=m)).json()
    assert {r["shift_type"] for r in rows} == {"day"}
    assert sum(r["is_open"] for r in rows) == 1
    assert sum(r["user_id"] is not None for r in rows) == 5  # Chris n'a pas de compte

    # Réimporter remplace l'ancien planning de la maison au lieu de le doubler
    res = await client.post("/api/v1/schedules/import", files=files, headers=m)
    assert res.json()["sheets"][0]["replaced"] == 7
    assert len((await client.get("/api/v1/schedules", params={"start": "2026-12-21", "end": "2026-12-27"}, headers=m)).json()) == 7

    e = await token_for(client, "DSP-1")
    assert (await client.post("/api/v1/schedules/import", files=files, headers=e)).status_code == 403
    bad = {"file": ("notes.xlsx", b"not an excel file", "application/octet-stream")}
    assert (await client.post("/api/v1/schedules/import", files=bad, headers=m)).status_code == 422

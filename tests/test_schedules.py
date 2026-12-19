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


async def test_move_and_edit_a_shift(client):
    m, amherst, bridge = await setup(client)
    add = {"site_id": amherst["id"], "date": "2026-12-21", "shift_type": "day", "employee_id": "DSP-1"}
    s = (await client.post("/api/v1/schedules", json={**add, "start_time": "08:00", "end_time": "14:00"}, headers=m)).json()
    url = f"/api/v1/schedules/{s['id']}"

    # Déplacé : les heures choisies restent les mêmes
    res = await client.patch(url, json={"date": "2026-12-22", "site_id": bridge["id"]}, headers=m)
    s = res.json()
    assert s["date"] == "2026-12-22" and s["site_id"] == bridge["id"]
    assert datetime.fromisoformat(s["start_at"]) == datetime(2026, 12, 22, 13, tzinfo=UTC)
    res = await client.patch(url, json={"end_time": "16:30"}, headers=m)
    assert datetime.fromisoformat(res.json()["start_at"]) == datetime(2026, 12, 22, 13, tzinfo=UTC)
    res = await client.patch(url, json={"shift_type": "evening"}, headers=m)
    assert datetime.fromisoformat(res.json()["start_at"]) == datetime(2026, 12, 22, 20, tzinfo=UTC)

    # La même personne à deux endroits : refusé, sauf si le manager confirme
    clash = {**add, "date": "2026-12-22", "shift_type": "evening"}
    res = await client.post("/api/v1/schedules", json=clash, headers=m)
    assert res.status_code == 409 and "3:00 PM – 11:00 PM at Bridge House" in res.json()["detail"]
    ok = await client.post("/api/v1/schedules", json={**clash, "shift_type": "day"}, headers=m)
    assert ok.status_code == 201  # 7 à 15 h touche 15 h sans se chevaucher
    assert (await client.patch(f"/api/v1/schedules/{ok.json()['id']}", json={"end_time": "15:30"}, headers=m)).status_code == 409
    assert (await client.post("/api/v1/schedules", json={**clash, "allow_overlap": True}, headers=m)).status_code == 201


async def test_giving_away_a_claimed_open_shift(client):
    m, amherst, _ = await setup(client)
    day = (date.today() + timedelta(days=3)).isoformat()
    s = (await client.post("/api/v1/schedules", json={"site_id": amherst["id"], "date": day, "shift_type": "day", "is_open": True}, headers=m)).json()
    url = f"/api/v1/schedules/{s['id']}"
    await client.post(f"{url}/claim", headers=await token_for(client, "DSP-1"))
    assert (await client.patch(url, json={"is_open": True, "note": "x"}, headers=m)).json()["claim_status"] == "pending"
    s = (await client.patch(url, json={"is_open": False, "employee_id": "DSP-2"}, headers=m)).json()
    assert (s["staff_name"], s["is_open"], s["claim_status"]) == ("Jordan Lee", False, "rejected")


async def test_copy_week(client):
    m, amherst, bridge = await setup(client)
    body = {"site_id": amherst["id"], "date": "2026-10-28", "shift_type": "overnight"}
    await client.post("/api/v1/schedules", json={**body, "employee_id": "DSP-1", "note": "once"}, headers=m)
    await client.post("/api/v1/schedules", json={**body, "shift_type": "day", "employee_id": "DSP-2"}, headers=m)
    await client.post("/api/v1/schedules", json={**body, "site_id": bridge["id"], "staff_name": "Chris"}, headers=m)
    await client.post("/api/v1/schedules", json={**body, "site_id": bridge["id"], "date": "2026-11-06", "is_open": True}, headers=m)
    await client.patch("/api/v1/employees/DSP-2/status", json={"status": "inactive"}, headers=m)

    week = {"from_monday": "2026-10-26", "to_monday": "2026-11-02"}
    assert (await client.post("/api/v1/schedules/copy-week", json=week, headers=await token_for(client, "DSP-1"))).status_code == 403
    assert (await client.post("/api/v1/schedules/copy-week", json={**week, "to_monday": "2026-11-03"}, headers=m)).status_code == 422
    res = await client.post("/api/v1/schedules/copy-week", json=week, headers=m)
    assert res.json() == {"copied": 2, "skipped_sites": ["Bridge House"]}
    rows = (await client.get("/api/v1/schedules", params={"start": "2026-11-02", "end": "2026-11-08", "site_id": amherst["id"]}, headers=m)).json()
    night = next(r for r in rows if r["shift_type"] == "overnight")
    # 11 PM reste 11 PM après le changement d'heure du 1er novembre
    assert datetime.fromisoformat(night["start_at"]) == datetime(2026, 11, 5, 4, tzinfo=UTC)
    assert night["staff_name"] == "Alex Patel" and night["note"] is None
    assert next(r for r in rows if r["shift_type"] == "day")["is_open"] is True  # compte désactivé
    assert (await client.post("/api/v1/schedules/copy-week", json={**week, "to_monday": "2026-10-19", "from_monday": "2026-01-05"}, headers=m)).status_code == 409


async def test_import_preview_changes_nothing(client):
    m, amherst, _ = await setup(client)
    files = {"file": ("s.xlsx", workbook(date(2026, 12, 21), ["Alex", "Chris", "", "", "", "", ""]), "application/octet-stream")}
    week = {"start": "2026-12-21", "end": "2026-12-27"}
    out = (await client.post("/api/v1/schedules/import", params={"preview": True}, files=files, headers=m)).json()
    assert out["preview"] and out["imported"] == 3
    assert out["sheets"][0]["names_without_account"] == ["Chris"] and out["sheets"][0]["open_shifts"] == 1
    assert (await client.get("/api/v1/schedules", params=week, headers=m)).json() == []

    await client.post("/api/v1/schedules/import", files=files, headers=m)
    rows = (await client.get("/api/v1/schedules", params=week, headers=m)).json()
    await client.patch(f"/api/v1/schedules/{rows[0]['id']}", json={"note": "Ask first"}, headers=m)
    sheet = (await client.post("/api/v1/schedules/import", params={"preview": True}, files=files, headers=m)).json()["sheets"][0]
    assert (sheet["replaced"], sheet["changed_in_app"]) == (3, 1)
    assert len((await client.get("/api/v1/schedules", params=week, headers=m)).json()) == 3

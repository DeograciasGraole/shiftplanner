# Échange de shift : le DSP propose, le collègue accepte, le manager approuve
from datetime import date, timedelta

from tests.conftest import make_user, token_for


async def setup(client):
    await make_user("MGR-1", "manager")
    m = await token_for(client, "MGR-1")
    amherst = (await client.post("/api/v1/sites", json={"name": "Amherst House"}, headers=m)).json()
    bridge = (await client.post("/api/v1/sites", json={"name": "Bridge House"}, headers=m)).json()
    await make_user("DSP-1", "employee", amherst["id"], full_name="Jordan Lee")
    await make_user("DSP-2", "employee", amherst["id"], full_name="Alex Patel")
    await make_user("DSP-3", "employee", bridge["id"], full_name="Chris Ali")
    day = date.today() + timedelta(days=3)

    async def shift(site, employee_id=None, shift_type="day", days=0, staff_name=None):
        body = {"site_id": site["id"], "date": (day + timedelta(days=days)).isoformat(), "shift_type": shift_type}
        if employee_id:
            body["employee_id"] = employee_id
        if staff_name:
            body["staff_name"] = staff_name
        res = await client.post("/api/v1/schedules", json=body, headers=m)
        assert res.status_code == 201, res.text
        return res.json()

    return m, amherst, bridge, shift


async def test_swap_flow_coworker_then_manager(client):
    m, amherst, _, shift = await setup(client)
    mine = await shift(amherst, "DSP-1", "day")
    hers = await shift(amherst, "DSP-2", "evening", days=1)
    rayan, meena = await token_for(client, "DSP-1"), await token_for(client, "DSP-2")

    res = await client.post("/api/v1/swaps", json={"give_schedule_id": mine["id"], "take_schedule_id": hers["id"], "message": "Can we switch?"}, headers=rayan)
    assert res.status_code == 201, res.text
    swap = res.json()
    assert swap["status"] == "pending_coworker" and swap["coworker"]["full_name"] == "Alex Patel"

    # Une seule demande à la fois pour ces shifts
    again = await client.post("/api/v1/swaps", json={"give_schedule_id": mine["id"], "take_schedule_id": hers["id"]}, headers=rayan)
    assert again.status_code == 409
    # Le manager ne voit rien tant que Alex n'a pas répondu
    assert (await client.get("/api/v1/swaps/pending", headers=m)).json() == []
    # Seule Alex peut répondre
    assert (await client.post(f"/api/v1/swaps/{swap['id']}/answer", json={"accept": True}, headers=rayan)).status_code == 403

    incoming = (await client.get("/api/v1/swaps/me", headers=meena)).json()
    assert [s["id"] for s in incoming] == [swap["id"]]
    res = await client.post(f"/api/v1/swaps/{swap['id']}/answer", json={"accept": True}, headers=meena)
    assert res.json()["status"] == "pending_manager"

    pending = (await client.get("/api/v1/swaps/pending", headers=m)).json()
    assert [s["id"] for s in pending] == [swap["id"]]
    assert (await client.get("/api/v1/swaps/pending", headers=rayan)).status_code == 403
    assert (await client.post(f"/api/v1/swaps/{swap['id']}/decision", json={"approve": True}, headers=meena)).status_code == 403

    res = await client.post(f"/api/v1/swaps/{swap['id']}/decision", json={"approve": True}, headers=m)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "approved"

    # Le planning est échangé
    start, end = mine["date"], hers["date"]
    week = {"start": start, "end": end}
    by_id = {s["id"]: s for s in (await client.get("/api/v1/schedules", params=week, headers=m)).json()}
    assert by_id[mine["id"]]["staff_name"] == "Alex Patel"
    assert by_id[hers["id"]]["staff_name"] == "Jordan Lee"
    history = (await client.get(f"/api/v1/schedules/{mine['id']}/history", headers=m)).json()
    assert history[-1]["action"] == "swapped"


async def test_declined_or_cancelled_swap_changes_nothing(client):
    m, amherst, _, shift = await setup(client)
    mine = await shift(amherst, "DSP-1", "day")
    hers = await shift(amherst, "DSP-2", "evening")
    rayan, meena = await token_for(client, "DSP-1"), await token_for(client, "DSP-2")

    first = (await client.post("/api/v1/swaps", json={"give_schedule_id": mine["id"], "take_schedule_id": hers["id"]}, headers=rayan)).json()
    res = await client.post(f"/api/v1/swaps/{first['id']}/answer", json={"accept": False}, headers=meena)
    assert res.json()["status"] == "declined"

    # Refusé : on peut redemander, puis annuler
    second = (await client.post("/api/v1/swaps", json={"give_schedule_id": mine["id"], "take_schedule_id": hers["id"]}, headers=rayan)).json()
    assert (await client.post(f"/api/v1/swaps/{second['id']}/cancel", headers=meena)).status_code == 403
    assert (await client.post(f"/api/v1/swaps/{second['id']}/cancel", headers=rayan)).json()["status"] == "cancelled"
    assert (await client.post(f"/api/v1/swaps/{second['id']}/answer", json={"accept": True}, headers=meena)).status_code == 409

    week = {"start": mine["date"], "end": mine["date"]}
    by_id = {s["id"]: s for s in (await client.get("/api/v1/schedules", params=week, headers=m)).json()}
    assert by_id[mine["id"]]["staff_name"] == "Jordan Lee"


async def test_swap_rules(client):
    m, amherst, bridge, shift = await setup(client)
    mine = await shift(amherst, "DSP-1", "day")
    hers = await shift(amherst, "DSP-2", "evening")
    unlinked = await shift(amherst, staff_name="Sam", shift_type="overnight")
    ahmed = await shift(bridge, "DSP-3", "day")
    rayan = await token_for(client, "DSP-1")
    post = lambda body: client.post("/api/v1/swaps", json=body, headers=rayan)  # noqa: E731

    # On ne donne que son propre shift
    assert (await post({"give_schedule_id": hers["id"], "take_schedule_id": mine["id"]})).status_code == 403
    # Un collègue sans compte ne peut pas recevoir de demande
    res = await post({"give_schedule_id": mine["id"], "take_schedule_id": unlinked["id"]})
    assert res.status_code == 422 and "Sam" in res.json()["detail"]
    # Pas d'accès à la maison de Bridge
    assert (await post({"give_schedule_id": mine["id"], "take_schedule_id": ahmed["id"]})).status_code == 403
    # Donner sans reprendre : le collègue doit travailler dans cette maison
    me = await make_user("DSP-9", "employee", bridge["id"], full_name="Bob Stone")
    assert (await post({"give_schedule_id": mine["id"], "coworker_id": str(me.id)})).status_code == 422
    # Il faut un collègue ou un shift
    assert (await post({"give_schedule_id": mine["id"]})).status_code == 422


async def test_manager_approval_checks_the_schedule_did_not_change(client):
    m, amherst, _, shift = await setup(client)
    mine = await shift(amherst, "DSP-1", "day")
    hers = await shift(amherst, "DSP-2", "evening")
    rayan, meena = await token_for(client, "DSP-1"), await token_for(client, "DSP-2")
    swap = (await client.post("/api/v1/swaps", json={"give_schedule_id": mine["id"], "take_schedule_id": hers["id"]}, headers=rayan)).json()
    await client.post(f"/api/v1/swaps/{swap['id']}/answer", json={"accept": True}, headers=meena)

    # Le manager a réaffecté le shift entre-temps
    await client.patch(f"/api/v1/schedules/{mine['id']}", json={"staff_name": "Someone Else"}, headers=m)
    res = await client.post(f"/api/v1/swaps/{swap['id']}/decision", json={"approve": True}, headers=m)
    assert res.status_code == 409
    # Il peut toujours refuser
    res = await client.post(f"/api/v1/swaps/{swap['id']}/decision", json={"approve": False, "note": "Shift reassigned"}, headers=m)
    assert res.json()["status"] == "rejected" and res.json()["manager_note"] == "Shift reassigned"

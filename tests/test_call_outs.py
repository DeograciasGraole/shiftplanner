# Call out : le DSP prévient, le manager confirme, le shift devient un open shift
from tests.test_swaps import setup
from tests.conftest import token_for


async def test_call_out_flow_opens_the_shift(client):
    m, amherst, _, shift = await setup(client)
    mine = await shift(amherst, "DSP-1", "evening")
    rayan, meena = await token_for(client, "DSP-1"), await token_for(client, "DSP-2")

    res = await client.post("/api/v1/call-outs", json={"schedule_id": mine["id"], "reason": "Sick", "note": "Fever"}, headers=rayan)
    assert res.status_code == 201, res.text
    co = res.json()
    assert co["status"] == "pending_manager" and co["reason"] == "Sick"

    # Une seule fois par shift, et plus d'échange possible pendant ce temps
    assert (await client.post("/api/v1/call-outs", json={"schedule_id": mine["id"], "reason": "Sick"}, headers=rayan)).status_code == 409
    swap = await client.post("/api/v1/swaps", json={"give_schedule_id": mine["id"], "coworker_id": (await client.get("/api/v1/me", headers=meena)).json()["id"]}, headers=rayan)
    assert swap.status_code == 409

    assert [c["id"] for c in (await client.get("/api/v1/call-outs/me", headers=rayan)).json()] == [co["id"]]
    assert (await client.get("/api/v1/call-outs/pending", headers=rayan)).status_code == 403
    assert (await client.post(f"/api/v1/call-outs/{co['id']}/decision", json={"approve": True}, headers=meena)).status_code == 403
    assert [c["id"] for c in (await client.get("/api/v1/call-outs/pending", headers=m)).json()] == [co["id"]]

    res = await client.post(f"/api/v1/call-outs/{co['id']}/decision", json={"approve": True}, headers=m)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "approved"
    s = res.json()["schedule"]
    assert s["is_open"] is True and s["user_id"] is None and s["note"].startswith("Called out — Jordan Lee (Sick)")
    history = (await client.get(f"/api/v1/schedules/{mine['id']}/history", headers=m)).json()
    assert history[-1]["action"] == "called_out"


async def test_call_out_rules_and_reject(client):
    m, amherst, _, shift = await setup(client)
    mine = await shift(amherst, "DSP-1", "day")
    hers = await shift(amherst, "DSP-2", "day")
    rayan = await token_for(client, "DSP-1")

    # Seulement ses propres shifts, et une raison de la liste
    assert (await client.post("/api/v1/call-outs", json={"schedule_id": hers["id"], "reason": "Sick"}, headers=rayan)).status_code == 403
    assert (await client.post("/api/v1/call-outs", json={"schedule_id": mine["id"], "reason": "Bored"}, headers=rayan)).status_code == 422

    co = (await client.post("/api/v1/call-outs", json={"schedule_id": mine["id"], "reason": "Family"}, headers=rayan)).json()
    res = await client.post(f"/api/v1/call-outs/{co['id']}/decision", json={"approve": False, "note": "Call me"}, headers=m)
    assert res.json()["status"] == "rejected" and res.json()["manager_note"] == "Call me"
    assert res.json()["schedule"]["user_id"] is not None and res.json()["schedule"]["is_open"] is False

    # Après un refus, on peut en refaire un, puis l'annuler
    co2 = (await client.post("/api/v1/call-outs", json={"schedule_id": mine["id"], "reason": "Transportation"}, headers=rayan)).json()
    assert (await client.post(f"/api/v1/call-outs/{co2['id']}/cancel", headers=rayan)).json()["status"] == "cancelled"
    assert (await client.post(f"/api/v1/call-outs/{co2['id']}/cancel", headers=rayan)).status_code == 409

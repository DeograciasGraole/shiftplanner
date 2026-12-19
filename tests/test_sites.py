# Maisons et individus : un employé ne voit que sa maison, seul un manager crée
from tests.conftest import make_user, token_for

AMHERST = {"name": "Amherst House", "address": "1 Test Lane, Springfield", "latitude": 42.95, "longitude": -71.5}


async def manager(client):
    await make_user("MGR-1", "manager")
    return await token_for(client, "MGR-1")


async def test_manager_creates_sites_and_residents(client):
    h = await manager(client)
    res = await client.post("/api/v1/sites", json=AMHERST, headers=h)
    assert res.status_code == 201
    site = res.json()
    assert site["clock_radius_m"] == 200
    assert (await client.post("/api/v1/sites", json=AMHERST, headers=h)).status_code == 409

    res = await client.post(f"/api/v1/sites/{site['id']}/residents", json={"full_name": "Chris Doe"}, headers=h)
    assert res.status_code == 201 and res.json()["initials"] == "CD"
    rid = res.json()["id"]
    details = {"date_of_birth": "1990-05-01", "allergies": ["Peanuts"], "medical_notes": "Takes meds at 8 AM"}
    assert (await client.patch(f"/api/v1/residents/{rid}", json=details, headers=h)).status_code == 200
    [chris] = (await client.get(f"/api/v1/sites/{site['id']}/residents", headers=h)).json()
    assert details.items() <= chris.items() and chris["likes"] == []
    res = await client.patch(f"/api/v1/residents/{rid}", json={"active": False}, headers=h)
    assert res.json()["active"] is False
    assert (await client.get(f"/api/v1/sites/{site['id']}/residents", headers=h)).json() == []


async def test_employee_sees_only_their_houses(client):
    h = await manager(client)
    amherst = (await client.post("/api/v1/sites", json=AMHERST, headers=h)).json()
    bridge = (await client.post("/api/v1/sites", json={"name": "Bridge House"}, headers=h)).json()
    await make_user("DSP-1", "employee", amherst["id"])
    e = await token_for(client, "DSP-1")

    names = [s["name"] for s in (await client.get("/api/v1/sites", headers=e)).json()]
    assert names == ["Amherst House"]
    assert (await client.get(f"/api/v1/sites/{bridge['id']}", headers=e)).status_code == 403
    assert (await client.get(f"/api/v1/sites/{bridge['id']}/residents", headers=e)).status_code == 403
    assert (await client.post("/api/v1/sites", json={"name": "Nope"}, headers=e)).status_code == 403

    # Un floater : le manager lui ajoute Bridge
    assert (await client.post(f"/api/v1/sites/{bridge['id']}/staff", json={"employee_id": "DSP-1"}, headers=h)).status_code == 204
    assert len((await client.get("/api/v1/sites", headers=e)).json()) == 2
    assert (await client.delete(f"/api/v1/sites/{bridge['id']}/staff/DSP-1", headers=h)).status_code == 204
    assert len((await client.get("/api/v1/sites", headers=e)).json()) == 1

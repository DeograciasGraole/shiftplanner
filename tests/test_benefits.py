# Avantages de l'employeur : écrits par le bureau, lus par tout le monde
from tests.conftest import make_user, token_for

ONE = {
    "title": "Retirement",
    "subtitle": "Savings plan",
    "color": "lime",
    "icon": "piggy",
    "intro": "Save for later with a company match.",
    "points": ["18 years old", "One year of work"],
    "links": [{"label": "Enroll now", "url": "https://example.com/enroll"}],
    "contact_email": "benefits@example.com",
    "sort_order": 2,
}


async def test_office_writes_and_staff_read(client):
    await make_user("MGR-B1", "manager")
    await make_user("DSP-B1", "employee")
    m, e = await token_for(client, "MGR-B1"), await token_for(client, "DSP-B1")

    assert (await client.post("/api/v1/benefits", json=ONE, headers=e)).status_code == 403
    res = await client.post("/api/v1/benefits", json=ONE, headers=m)
    assert res.status_code == 201
    b = res.json()
    first = (await client.post("/api/v1/benefits", json={"title": "Insurance", "sort_order": 1}, headers=m)).json()
    hidden = (await client.post("/api/v1/benefits", json={"title": "Draft", "visible": False}, headers=m)).json()

    staff = (await client.get("/api/v1/benefits", headers=e)).json()
    assert [x["title"] for x in staff] == ["Insurance", "Retirement"]  # dans l'ordre, sans le brouillon
    assert staff[1]["points"] == ONE["points"] and staff[1]["links"][0]["label"] == "Enroll now"
    assert any(x["id"] == hidden["id"] for x in (await client.get("/api/v1/benefits", headers=m)).json())

    res = await client.put(f"/api/v1/benefits/{b['id']}", json={**ONE, "subtitle": " ", "points": []}, headers=m)
    assert res.status_code == 200 and res.json()["subtitle"] is None and res.json()["points"] == []
    assert (await client.put(f"/api/v1/benefits/{b['id']}", json=ONE, headers=e)).status_code == 403

    assert (await client.delete(f"/api/v1/benefits/{first['id']}", headers=e)).status_code == 403
    assert (await client.delete(f"/api/v1/benefits/{first['id']}", headers=m)).status_code == 204
    assert (await client.delete(f"/api/v1/benefits/{first['id']}", headers=m)).status_code == 404


async def test_fields_are_checked(client):
    await make_user("MGR-B2", "manager")
    m = await token_for(client, "MGR-B2")
    bad = [
        {**ONE, "title": ""},
        {**ONE, "color": "neon"},
        {**ONE, "icon": "rocket"},
        {**ONE, "links": [{"label": "Site", "url": "http://example.com/page"}]},
        {**ONE, "links": [{"label": "Run", "url": "javascript:alert(1)"}]},
        {**ONE, "contact_email": "not an email"},
        {**ONE, "points": ["x"] * 16},
    ]
    for body in bad:
        assert (await client.post("/api/v1/benefits", json=body, headers=m)).status_code == 422, body

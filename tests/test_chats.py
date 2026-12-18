# Messagerie : deux groupes par maison, et personne ne lit les messages d'une maison où il ne travaille pas
from tests.conftest import make_user, token_for


async def setup_houses(client):
    await make_user("MGR-1", "manager", full_name="Mona Manager")
    h = await token_for(client, "MGR-1")
    a = (await client.post("/api/v1/sites", json={"name": "Amherst House"}, headers=h)).json()["id"]
    b = (await client.post("/api/v1/sites", json={"name": "Bridge House"}, headers=h)).json()["id"]
    await make_user("DSP-A", "employee", a, full_name="Ana")
    await make_user("DSP-B", "employee", b, full_name="Ben")
    return h, await token_for(client, "DSP-A"), await token_for(client, "DSP-B"), a, b


async def groups(client, headers):
    res = await client.get("/api/v1/chats", headers=headers)
    assert res.status_code == 200
    return {(g["site_name"], g["kind"]): g for g in res.json()}


async def test_two_groups_per_house_only_where_i_work(client):
    h, ana, ben, a, b = await setup_houses(client)
    assert set(await groups(client, ana)) == {("Amherst House", "house"), ("Amherst House", "team")}
    assert set(await groups(client, ben)) == {("Bridge House", "house"), ("Bridge House", "team")}
    assert len(await groups(client, h)) == 4


async def test_no_access_to_another_house(client):
    h, ana, ben, a, b = await setup_houses(client)
    for kind in ("house", "team"):
        base = f"/api/v1/chats/{b}/{kind}"
        assert (await client.get(f"{base}/messages", headers=ana)).status_code == 403
        assert (await client.post(f"{base}/messages", json={"text": "hi"}, headers=ana)).status_code == 403
        assert (await client.post(f"{base}/read", headers=ana)).status_code == 403
        assert (await client.get(f"{base}/members", headers=ana)).status_code == 403
    assert (await client.get(f"/api/v1/chats/{a}/house/messages")).status_code in (401, 403)

    # Un floater ajouté à Bridge y accède, et perd l'accès quand on le retire
    await client.post(f"/api/v1/sites/{b}/staff", json={"employee_id": "DSP-A"}, headers=h)
    assert (await client.get(f"/api/v1/chats/{b}/house/messages", headers=ana)).status_code == 200
    await client.delete(f"/api/v1/sites/{b}/staff/DSP-A", headers=h)
    assert (await client.get(f"/api/v1/chats/{b}/house/messages", headers=ana)).status_code == 403


async def test_hr_nurse_coordinator_only_in_the_team_group_of_their_houses(client):
    h, ana, ben, a, b = await setup_houses(client)
    for code, role in (("HR-1", "hr"), ("RN-1", "nurse"), ("CO-1", "coordinator")):
        await make_user(code, role, full_name=role)
        t = await token_for(client, code)
        assert await groups(client, t) == {}  # aucune maison attribuée : rien
        assert (await client.post(f"/api/v1/sites/{a}/staff", json={"employee_id": code}, headers=h)).status_code == 204
        assert set(await groups(client, t)) == {("Amherst House", "team")}
        assert (await client.get(f"/api/v1/chats/{a}/house/messages", headers=t)).status_code == 403
        assert (await client.get(f"/api/v1/chats/{b}/team/messages", headers=t)).status_code == 403
        assert (await client.post(f"/api/v1/chats/{a}/team/messages", json={"text": "Hello"}, headers=t)).status_code == 201

    async def names(kind):
        return {m["full_name"] for m in (await client.get(f"/api/v1/chats/{a}/{kind}/members", headers=ana)).json()}

    assert await names("house") == {"Ana", "Mona Manager"}
    assert await names("team") == {"Ana", "Mona Manager", "hr", "nurse", "coordinator"}


async def test_messages_unread_and_history(client):
    h, ana, ben, a, b = await setup_houses(client)
    url = f"/api/v1/chats/{a}/house"
    for i in range(3):
        res = await client.post(f"{url}/messages", json={"text": f"  m{i} "}, headers=h)
        assert res.status_code == 201 and res.json()["sender_role"] == "manager"
    assert (await client.post(f"{url}/messages", json={"text": "   "}, headers=h)).status_code == 422
    assert (await client.post(f"{url}/messages", json={"text": "x" * 2001}, headers=h)).status_code == 422

    g = (await groups(client, ana))[("Amherst House", "house")]
    assert g["unread"] == 3 and g["last_message"]["text"] == "m2"
    assert (await groups(client, ana))[("Amherst House", "team")]["unread"] == 0
    assert (await groups(client, h))[("Amherst House", "house")]["unread"] == 0  # les miens ne comptent pas

    assert (await client.post(f"{url}/read", headers=ana)).status_code == 204
    assert (await groups(client, ana))[("Amherst House", "house")]["unread"] == 0
    await client.post(f"{url}/messages", json={"text": "m3"}, headers=h)
    assert (await groups(client, ana))[("Amherst House", "house")]["unread"] == 1
    assert (await client.post(f"{url}/read", headers=ana)).status_code == 204

    last = (await client.get(f"{url}/messages", params={"limit": 2}, headers=ana)).json()
    assert [m["text"] for m in last] == ["m2", "m3"]
    older = (await client.get(f"{url}/messages", params={"before": last[0]["created_at"]}, headers=ana)).json()
    assert [m["text"] for m in older] == ["m0", "m1"]


async def test_new_employee_is_not_a_manager(client):
    h, ana, ben, a, b = await setup_houses(client)
    body = {"full_name": "New Staff", "employee_id": "DSP-9", "site_id": a}
    res = await client.post("/api/v1/employees", json=body, headers=h)
    assert res.status_code == 201 and res.json()["employee"]["role"] == "employee"
    res = await client.post("/api/v1/employees", json={**body, "employee_id": "RN-9", "role": "nurse"}, headers=h)
    assert res.json()["employee"]["role"] == "nurse"
    assert (await client.post("/api/v1/employees", json={**body, "employee_id": "X-9", "role": "super_admin"}, headers=h)).status_code == 422

# Les deux failles de la route employés sont fermées
from tests.conftest import make_user, token_for


async def test_create_employee_needs_a_manager(client):
    site_id = None
    body = {"full_name": "New Person", "employee_id": "DSP-9000", "site_id": "00000000-0000-0000-0000-000000000001"}
    assert (await client.post("/api/v1/employees", json=body)).status_code in (401, 403)

    await make_user("DSP-1", "employee", site_id)
    res = await client.post("/api/v1/employees", json=body, headers=await token_for(client, "DSP-1"))
    assert res.status_code == 403

    await make_user("MGR-1", "manager")
    res = await client.post("/api/v1/employees", json=body, headers=await token_for(client, "MGR-1"))
    assert res.status_code == 201
    assert len(res.json()["activation_code"]) == 6


async def test_employee_import_is_not_a_fake_success(client):
    await make_user("DSP-1", "employee")
    await make_user("MGR-1", "manager")
    assert (await client.post("/api/v1/employees/import")).status_code in (401, 403)
    res = await client.post("/api/v1/employees/import", headers=await token_for(client, "DSP-1"))
    assert res.status_code == 403
    res = await client.post("/api/v1/employees/import", headers=await token_for(client, "MGR-1"))
    assert res.status_code == 501

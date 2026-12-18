# Notifications push : seulement aux membres du groupe, jamais à l'auteur ni aux autres maisons
import pytest
from sqlalchemy import select

from app.models.devices_tokens import DeviceToken
from app.services import push_service
from tests.conftest import token_for
from tests.test_chats import setup_houses
from tests.conftest import make_user


@pytest.fixture
def sent(monkeypatch):
    calls = []

    async def fake_send(client, url, token, title, body, group, channel):
        calls.append((token, title, body, group))
        return token != "gone"

    monkeypatch.setattr(push_service.settings, "firebase_credentials", "fake.json")
    monkeypatch.setattr(push_service, "_access", lambda: ("project", "access"))
    monkeypatch.setattr(push_service, "_send", fake_send)
    return calls


async def register(client, headers, token):
    assert (await client.post("/api/v1/devices", json={"token": token}, headers=headers)).status_code == 204


async def test_push_only_to_members_of_the_group(client, sent):
    h, ana, ben, a, b = await setup_houses(client)
    await make_user("RN-1", "nurse", a, full_name="Nora")
    nurse = await token_for(client, "RN-1")
    for headers, name in ((h, "mona"), (ana, "ana"), (ben, "ben"), (nurse, "nora")):
        await register(client, headers, name)

    async def post(kind, headers):
        sent.clear()
        res = await client.post(f"/api/v1/chats/{a}/{kind}/messages", json={"text": "CD is sick"}, headers=headers)
        assert res.status_code == 201
        return {c[0] for c in sent}

    assert await post("house", h) == {"ana"}  # ni l'auteur, ni Ben (Bridge), ni la nurse
    assert sent[0][1:] == ("Amherst House · House team", "New message from Mona Manager", f"chats/{a}/house")
    assert await post("team", ana) == {"mona", "nora"}

    # Retirée de la maison, elle ne reçoit plus rien
    await client.post(f"/api/v1/sites/{a}/staff", json={"employee_id": "DSP-B"}, headers=h)
    assert await post("house", h) == {"ana", "ben"}
    await client.delete(f"/api/v1/sites/{a}/staff/DSP-B", headers=h)
    assert await post("house", h) == {"ana"}


async def test_phone_follows_the_last_login_and_stops_at_logout(client, db, sent):
    h, ana, ben, a, b = await setup_houses(client)
    await register(client, ana, "phone")
    await register(client, ben, "phone")  # Ben se connecte sur le téléphone d'Ana
    await client.post(f"/api/v1/chats/{a}/house/messages", json={"text": "Hi"}, headers=h)
    assert sent == []

    login = (await client.post("/api/v1/login", json={"identifier": "DSP-B", "password": "TestPass123"})).json()
    body = {"refresh_token": login["refresh_token"], "device_token": "phone"}
    assert (await client.post("/api/v1/logout", json=body)).status_code == 200
    assert (await db.execute(select(DeviceToken))).first() is None


async def test_uninstalled_phones_are_forgotten(client, db, sent):
    h, ana, ben, a, b = await setup_houses(client)
    await register(client, ana, "gone")
    await client.post(f"/api/v1/chats/{a}/house/messages", json={"text": "Hi"}, headers=h)
    assert len(sent) == 1
    assert (await db.execute(select(DeviceToken))).first() is None

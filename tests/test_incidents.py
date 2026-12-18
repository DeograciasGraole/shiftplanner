# Incidents : envoi par le staff de la maison, suivi par les managers, rien pour les autres
from datetime import UTC, datetime, timedelta

from tests.conftest import make_user, token_for
from tests.test_chats import setup_houses
from tests.test_push import register, sent  # noqa: F401

URL = "/api/v1/incidents"


def report(site_id, **extra):
    return {
        "site_id": site_id, "individual": "CD", "occurred_at": datetime.now(UTC).isoformat(),
        "categories": ["Medication refusal"], "occurred": "Refused the 8 AM dose twice.",
        "details": {"medication_refusal": {"attempts": 2, "nurse_notified": True}}, **extra,
    }


async def test_only_the_reporter_and_managers_read_it(client):
    h, ana, ben, a, b = await setup_houses(client)
    await make_user("DSP-A2", "employee", a, full_name="Abe")
    abe = await token_for(client, "DSP-A2")

    assert (await client.post(URL, json=report(b), headers=ana)).status_code == 403  # pas sa maison
    res = await client.post(URL, json=report(a), headers=ana)
    assert res.status_code == 201, res.text
    i = res.json()
    assert i["status"] == "submitted" and i["reporter_name"] == "Ana" and i["site_name"] == "Amherst House"
    assert i["details"]["medication_refusal"]["attempts"] == 2

    for headers, n in ((ana, 1), (abe, 0), (ben, 0), (h, 1)):
        assert len((await client.get(URL, headers=headers)).json()) == n
        assert (await client.get(f"{URL}/{i['id']}", headers=headers)).status_code == (200 if n else 404)


async def test_access_ends_with_the_house(client):
    h, ana, ben, a, b = await setup_houses(client)
    await client.post(f"/api/v1/sites/{b}/staff", json={"employee_id": "DSP-A"}, headers=h)
    i = (await client.post(URL, json=report(b), headers=ana)).json()
    assert len((await client.get(URL, headers=ana)).json()) == 1
    await client.delete(f"/api/v1/sites/{b}/staff/DSP-A", headers=h)
    assert (await client.get(URL, headers=ana)).json() == []
    assert (await client.get(f"{URL}/{i['id']}", headers=ana)).status_code == 404


async def test_review_by_a_manager(client):
    h, ana, ben, a, b = await setup_houses(client)
    i = (await client.post(URL, json=report(a), headers=ana)).json()
    url = f"{URL}/{i['id']}"
    assert (await client.post(f"{url}/status", json={"status": "in_review"}, headers=ana)).status_code == 403
    assert (await client.post(f"{url}/notes", json={"text": "x"}, headers=ana)).status_code == 403

    assert (await client.post(f"{url}/status", json={"status": "closed"}, headers=h)).status_code == 409
    res = await client.post(f"{url}/status", json={"status": "in_review"}, headers=h)
    assert res.status_code == 200 and res.json()["status_by_name"] == "Mona Manager"
    assert (await client.post(f"{url}/status", json={"status": "in_review"}, headers=h)).status_code == 409
    res = await client.post(f"{url}/notes", json={"text": "Called the guardian."}, headers=h)
    assert [n["text"] for n in res.json()["notes"]] == ["Called the guardian."]
    for s in ("closed", "in_review"):  # fermer puis rouvrir
        assert (await client.post(f"{url}/status", json={"status": s}, headers=h)).json()["status"] == s

    mine = (await client.get(url, headers=ana)).json()
    assert mine["status"] == "in_review" and mine["notes"] == []  # notes entre managers


async def test_required_answers(client):
    h, ana, ben, a, b = await setup_houses(client)

    async def code(**extra):
        return (await client.post(URL, json=report(a, **extra), headers=ana)).status_code

    ok = {"individual_no_injury": True}
    assert await code(categories=[]) == 422
    assert await code(categories=["Nope"]) == 422
    assert await code(occurred="  ") == 422
    assert await code(categories=["Fall"]) == 422  # body check manquant
    assert await code(categories=["Fall"], body_check=ok) == 201
    mark = {"person": "individual", "view": "front", "zone": "left_knee", "label": "Left knee", "types": ["Bruise"]}
    assert await code(categories=["Fall"], body_check={"marks": [mark]}) == 201
    assert await code(categories=["Fall"], body_check={"marks": [{**mark, "person": "staff"}]}) == 422
    assert await code(categories=["Seizure"], body_check=ok) == 422  # durée manquante
    assert await code(categories=["Seizure"], body_check=ok, details={"seizure": {"duration_minutes": 3}}) == 201
    assert await code(categories=["Physical Restraint utilized"], body_check=ok) == 422
    assert await code(occurred_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat()) == 422
    assert await code(occurred_at=(datetime.now(UTC) - timedelta(days=40)).isoformat()) == 422


async def test_individual_must_live_in_the_house(client):
    h, ana, ben, a, b = await setup_houses(client)
    here = (await client.post(f"/api/v1/sites/{a}/residents", json={"full_name": "Chris Doe"}, headers=h)).json()["id"]
    there = (await client.post(f"/api/v1/sites/{b}/residents", json={"full_name": "Jo Smith"}, headers=h)).json()["id"]
    res = await client.post(URL, json=report(a, resident_id=here, individual="Chris Doe"), headers=ana)
    assert res.json()["individual"] == "CD"  # initiales, jamais le nom
    assert (await client.post(URL, json=report(a, resident_id=there), headers=ana)).status_code == 422


async def test_answers_needed_for_the_paper_form(client):
    h, ana, ben, a, b = await setup_houses(client)
    res = await client.post(URL, json=report(
        a, categories=["Other (Medical)"], details={"other_medical": "Choking"},
        notified=[{"relationship": "Guardian", "name": "Pat", "contacted_at": "2026-12-18T14:15:00-05:00"}],
    ), headers=ana)
    assert res.status_code == 201, res.text
    i = res.json()
    assert i["details"]["other_medical"] == "Choking" and i["resident_id"] is None
    assert datetime.fromisoformat(i["notified"][0]["contacted_at"]) == datetime(2026, 12, 18, 19, 15, tzinfo=UTC)


async def test_notifications(client, sent):  # noqa: F811
    h, ana, ben, a, b = await setup_houses(client)
    for headers, name in ((h, "mona"), (ana, "ana"), (ben, "ben")):
        await register(client, headers, name)
    i = (await client.post(URL, json=report(a), headers=ana)).json()
    assert sent == [("mona", "Amherst House · New incident", "Reported by Ana", f"incidents/{i['id']}")]
    sent.clear()
    await client.post(f"{URL}/{i['id']}/status", json={"status": "in_review"}, headers=h)
    assert sent == [("ana", "Amherst House · Incident report", "Your report is in review", f"incidents/{i['id']}")]

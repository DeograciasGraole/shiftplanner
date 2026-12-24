# Rapports CSNI du DSP : envoi par le staff de la maison, revue par le bureau
from datetime import UTC, datetime

from tests.conftest import make_user, token_for
from tests.test_chats import setup_houses

URL = "/api/v1/reports"

DATA = {
    "medication": {
        "types": ["Wrong time"], "medications": [{"name": "Med A", "dose": "10 mg", "route": "Oral"}],
        "what_happened": "Given at 10 AM instead of 8 AM.",
    },
    "seizure": {
        "duration_minutes": 2, "duration_seconds": 30, "typical": "yes",
        "signs": {"eyes": ["Rolled up"], "movement": ["Right arm"]}, "after": ["Sleepy"],
    },
    "restraint": {
        "least_restrictive": "Verbal redirection.", "reasons": ["Substantial risk of serious physical harm/injury to self or others"],
        "intervention": "Two-person hold.", "duration_minutes": 3, "injury_checked": True, "staff": "AB, CD",
    },
    "fire_drill": {"awake": True, "evacuation_seconds": 95, "exit_used": "Back door", "alarm_tested": True},
    "nursing": {"injury": "Small cut on the hand.", "contact": "phone"},
}


def report(kind, site_id, **extra):
    body = {"kind": kind, "site_id": site_id, "occurred_at": datetime.now(UTC).isoformat(), "data": DATA[kind]}
    if kind != "fire_drill":
        body["individual"] = "CD"
    return {**body, **extra}


async def test_every_kind_is_accepted(client):
    h, ana, ben, a, b = await setup_houses(client)
    for kind in DATA:
        res = await client.post(URL, json=report(kind, a), headers=ana)
        assert res.status_code == 201, (kind, res.text)
        assert res.json()["kind"] == kind and res.json()["status"] == "submitted"
    assert len((await client.get(URL, headers=h)).json()) == 5
    assert [r["kind"] for r in (await client.get(f"{URL}?kind=seizure", headers=h)).json()] == ["seizure"]


async def test_form_fields_are_checked(client):
    h, ana, ben, a, b = await setup_houses(client)
    bad = [
        report("medication", a, data={**DATA["medication"], "types": ["Made up"]}),
        report("medication", a, data={**DATA["medication"], "medications": []}),
        report("seizure", a, data={**DATA["seizure"], "signs": {"eyes": ["Glowing"]}}),
        report("restraint", a, data={**DATA["restraint"], "staff": ""}),
        report("seizure", a, individual=None),  # il faut l'individu, sauf pour l'exercice d'incendie
        {**report("nursing", a), "kind": "other"},
    ]
    for body in bad:
        assert (await client.post(URL, json=body, headers=ana)).status_code == 422, body


async def test_only_the_reporter_and_managers_read_it(client):
    h, ana, ben, a, b = await setup_houses(client)
    await make_user("DSP-A2", "employee", a, full_name="Abe")
    abe = await token_for(client, "DSP-A2")
    assert (await client.post(URL, json=report("seizure", b), headers=ana)).status_code == 403  # pas sa maison
    r = (await client.post(URL, json=report("seizure", a), headers=ana)).json()
    for headers, n in ((ana, 1), (abe, 0), (ben, 0), (h, 1)):
        assert len((await client.get(URL, headers=headers)).json()) == n
        assert (await client.get(f"{URL}/{r['id']}", headers=headers)).status_code == (200 if n else 404)


async def test_review_by_the_office(client):
    h, ana, ben, a, b = await setup_houses(client)
    r = (await client.post(URL, json=report("restraint", a), headers=ana)).json()
    url = f"{URL}/{r['id']}"
    review = {"pm_review": "Debriefed with staff.", "program": "MANDT", "staff_certified": True}
    assert (await client.put(f"{url}/review", json={"review": review}, headers=ana)).status_code == 403
    assert (await client.post(f"{url}/status", json={"status": "in_review"}, headers=ana)).status_code == 403

    res = await client.put(f"{url}/review", json={"review": review}, headers=h)
    assert res.status_code == 200 and res.json()["review"]["program"] == "MANDT"
    assert res.json()["review_by_name"] == "Mona Manager"
    bad = await client.put(f"{url}/review", json={"review": {"staff_certified": "maybe"}}, headers=h)
    assert bad.status_code == 422
    assert (await client.post(f"{url}/notes", json={"text": "Retraining Friday."}, headers=h)).status_code == 201
    assert (await client.post(f"{url}/status", json={"status": "closed"}, headers=h)).status_code == 409
    for s in ("in_review", "closed"):
        assert (await client.post(f"{url}/status", json={"status": s}, headers=h)).json()["status"] == s

    mine = (await client.get(url, headers=ana)).json()  # le DSP ne voit pas la revue ni les notes
    assert mine["status"] == "closed" and mine["review"] == {} and mine["notes"] == []

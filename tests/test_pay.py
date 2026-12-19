# Paie : périodes de deux semaines finies le dimanche, overtime par semaine, chacun voit la sienne
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import update

from app.core.database import AsyncSessionLocal
from app.models.shifts import Shift
from app.models.user import User
from app.services.pay_service import estimate, period_start
from app.services.schedule_service import LOCAL_TZ
from tests.conftest import make_user, token_for

URL = "/api/v1/pay/me"


@pytest.mark.parametrize("day,start", [
    ("2026-11-30", "2026-11-30"), ("2026-12-13", "2026-11-30"), ("2026-12-14", "2026-12-14"),
    ("2026-12-27", "2026-12-14"), ("2026-12-28", "2026-12-28"), ("2026-11-29", "2026-11-16"),
])
def test_period_start(day, start):
    assert period_start(date.fromisoformat(day)) == date.fromisoformat(start)


def test_estimate():
    pay = estimate(Decimal("40"), Decimal("8.25"), Decimal("19.50"))
    assert (pay.regular_pay, pay.overtime_pay) == (Decimal("780.00"), Decimal("241.31"))
    assert pay.gross == Decimal("1021.31")
    assert pay.net == pay.gross - Decimal("102.13") - Decimal("63.32") - Decimal("14.81")
    assert estimate(Decimal(40), Decimal(0), None) is None


async def work(user, site_id, start: datetime, hours: float | None, **extra):
    async with AsyncSessionLocal() as session:
        at = start.replace(tzinfo=LOCAL_TZ)
        session.add(Shift(
            user_id=user.id, site_id=site_id, clock_in_at=at,
            clock_out_at=at + timedelta(hours=hours) if hours else None,
            hours_worked=Decimal(str(hours)) if hours else None, status="completed" if hours else "active", **extra,
        ))
        await session.commit()


async def test_my_pay_period(client):
    await make_user("MGR-1", "manager")
    m = await token_for(client, "MGR-1")
    site = (await client.post("/api/v1/sites", json={"name": "Amherst House"}, headers=m)).json()
    ana = await make_user("DSP-A", "employee", site["id"], full_name="Ana")
    ben = await make_user("DSP-B", "employee", site["id"], full_name="Ben")
    a, b = await token_for(client, "DSP-A"), await token_for(client, "DSP-B")

    # Semaine 1 : 45 h dont une nuit commencée le dimanche ; semaine 2 : 10 h, pas d'overtime
    for d in (30,):
        await work(ana, site["id"], datetime(2026, 11, d, 7), 12)
    for d in (1, 2):
        await work(ana, site["id"], datetime(2026, 12, d, 7), 12)
    await work(ana, site["id"], datetime(2026, 12, 6, 23), 9)
    await work(ana, site["id"], datetime(2026, 12, 7, 15), 10, adjust_status="pending")
    await work(ana, site["id"], datetime(2026, 12, 8, 7), 8, approval_status="rejected")
    await work(ana, site["id"], datetime(2026, 12, 14, 0), 8)  # période suivante
    await work(ben, site["id"], datetime(2026, 12, 1, 7), 8)

    res = await client.get(URL, params={"day": "2026-12-13"}, headers=a)
    assert res.status_code == 200, res.text
    p = res.json()
    assert (p["start"], p["end"], p["pay_date"]) == ("2026-11-30", "2026-12-13", "2026-12-18")
    assert [(float(w["regular"]), float(w["overtime"])) for w in p["weeks"]] == [(40, 5), (10, 0)]
    assert float(p["weeks"][0]["days"][6]["overtime"]) == 5
    assert float(p["total"]) == 55 and p["pay"] is None  # pas de taux, pas de montant
    assert len(p["shifts"]) == 5 and p["shifts"][0]["correction_pending"] is True
    assert p["shifts"][0]["site_name"] == "Amherst House"

    async with AsyncSessionLocal() as session:
        await session.execute(update(User).where(User.id == ana.id).values(hourly_rate=Decimal("20")))
        await session.commit()
    pay = (await client.get(URL, params={"day": "2026-11-30"}, headers=a)).json()["pay"]
    assert float(pay["gross"]) == 50 * 20 + 5 * 30

    # Ben ne voit que ses heures ; sans jour, c'est la période d'aujourd'hui
    assert float((await client.get(URL, params={"day": "2026-12-01"}, headers=b)).json()["total"]) == 8
    assert (await client.get(URL, headers=b)).json()["is_current"] is True
    assert (await client.get(URL)).status_code in (401, 403)


async def test_shift_in_progress(client):
    await make_user("MGR-1", "manager")
    m = await token_for(client, "MGR-1")
    site = (await client.post("/api/v1/sites", json={"name": "Amherst House"}, headers=m)).json()
    ana = await make_user("DSP-A", "employee", site["id"])
    await work(ana, site["id"], datetime(2026, 12, 15, 7), None)
    p = (await client.get(URL, params={"day": "2026-12-15"}, headers=await token_for(client, "DSP-A"))).json()
    assert float(p["total"]) == 0 and p["shifts"][0]["hours"] is None

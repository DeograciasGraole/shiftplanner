# Heures et paie : périodes de deux semaines, du lundi au dimanche, payées le vendredi suivant.
# Une estimation pour l'employé : la fiche de paie officielle reste celle du service de paie.
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.shifts import Shift
from app.models.sites import Site
from app.models.user import User
from app.schema.pay import PayDay, PayEstimate, PayPeriodResponse, PayShift, PayWeek
from app.services.schedule_service import LOCAL_TZ

# Un lundi où une période commence : celle du 30 novembre au 13 décembre 2026, payée le 18
PERIOD_ANCHOR = date(2026, 11, 30)
PERIOD_DAYS = 14
# La paie tombe le vendredi qui suit le dimanche de fin
PAY_DELAY = timedelta(days=5)

# Overtime : 1,5 fois le taux après 40 h dans la même semaine
OVERTIME_AFTER = Decimal(40)
OVERTIME_MULTIPLIER = Decimal("1.5")

# Retenues estimées ; le fédéral dépend du W-4 de chacun, et le New Hampshire ne taxe pas les salaires
FEDERAL_RATE = Decimal("0.10")
SOCIAL_SECURITY_RATE = Decimal("0.062")
MEDICARE_RATE = Decimal("0.0145")

ZERO = Decimal(0)


def cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), ROUND_HALF_UP)


def period_start(day: date) -> date:
    """Premier jour de la période qui contient ce jour."""
    return day - timedelta(days=(day - PERIOD_ANCHOR).days % PERIOD_DAYS)


def estimate(regular: Decimal, overtime: Decimal, rate: Decimal | None) -> PayEstimate | None:
    if not rate:
        return None
    overtime_rate = rate * OVERTIME_MULTIPLIER
    regular_pay, overtime_pay = cents(regular * rate), cents(overtime * overtime_rate)
    gross = regular_pay + overtime_pay
    federal, social, medicare = (cents(gross * r) for r in (FEDERAL_RATE, SOCIAL_SECURITY_RATE, MEDICARE_RATE))
    return PayEstimate(
        hourly_rate=rate, overtime_rate=overtime_rate, regular_pay=regular_pay, overtime_pay=overtime_pay, gross=gross,
        federal=federal, social_security=social, medicare=medicare, net=gross - federal - social - medicare,
    )


async def my_pay_period(db: AsyncSession, current_user: User, day: date | None) -> PayPeriodResponse:
    today = datetime.now(LOCAL_TZ).date()
    start = period_start(day or today)
    end = start + timedelta(days=PERIOD_DAYS - 1)

    start_at = datetime.combine(start, datetime.min.time(), LOCAL_TZ)
    end_at = datetime.combine(end + timedelta(days=1), datetime.min.time(), LOCAL_TZ)
    query = (
        select(Shift, Site.name)
        .join(Site, Site.id == Shift.site_id)
        .where(
            Shift.user_id == current_user.id, Shift.approval_status != "rejected",
            Shift.clock_in_at >= start_at, Shift.clock_in_at < end_at,
        )
        .order_by(Shift.clock_in_at)
    )

    weeks = []
    for i in range(PERIOD_DAYS // 7):
        monday = start + timedelta(days=7 * i)
        days = [PayDay(day=monday + timedelta(days=d), regular=ZERO, overtime=ZERO) for d in range(7)]
        weeks.append(PayWeek(start=monday, end=monday + timedelta(days=6), regular=ZERO, overtime=ZERO, days=days))

    shifts = []
    for shift, site_name in (await db.execute(query)).all():
        # Un shift de nuit compte le jour où il commence
        index = (shift.clock_in_at.astimezone(LOCAL_TZ).date() - start).days
        week, pay_day = weeks[index // 7], weeks[index // 7].days[index % 7]
        hours = shift.hours_worked or ZERO
        regular = min(hours, max(ZERO, OVERTIME_AFTER - week.regular))
        overtime = hours - regular
        for bucket in (week, pay_day):
            bucket.regular += regular
            bucket.overtime += overtime
        shifts.append(PayShift(
            id=shift.id, site_name=site_name, clock_in_at=shift.clock_in_at, clock_out_at=shift.clock_out_at,
            hours=shift.hours_worked, overtime=overtime,
            correction_pending="pending" in (shift.adjust_status, shift.out_adjust_status),
        ))

    regular = sum((w.regular for w in weeks), ZERO)
    overtime = sum((w.overtime for w in weeks), ZERO)
    return PayPeriodResponse(
        start=start, end=end, pay_date=end + PAY_DELAY, is_current=start <= today <= end,
        regular=regular, overtime=overtime, total=regular + overtime,
        weeks=weeks, shifts=shifts[::-1], pay=estimate(regular, overtime, current_user.hourly_rate),
    )

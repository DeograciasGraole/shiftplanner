from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel


class PayDay(BaseModel):
    day: date
    regular: Decimal
    overtime: Decimal


# Une semaine de la période, du lundi au dimanche : l'overtime se compte par semaine
class PayWeek(BaseModel):
    start: date
    end: date
    regular: Decimal
    overtime: Decimal
    days: list[PayDay]


class PayShift(BaseModel):
    id: UUID
    site_name: str
    clock_in_at: datetime
    clock_out_at: datetime | None
    # None tant que le shift est en cours
    hours: Decimal | None
    overtime: Decimal
    # Une correction d'heure attend la réponse du manager : le total peut encore changer
    correction_pending: bool


# Estimation de la paie ; absente si le manager n'a pas encore donné le taux horaire
class PayEstimate(BaseModel):
    hourly_rate: Decimal
    overtime_rate: Decimal
    regular_pay: Decimal
    overtime_pay: Decimal
    gross: Decimal
    federal: Decimal
    social_security: Decimal
    medicare: Decimal
    net: Decimal


class PayPeriodResponse(BaseModel):
    start: date
    end: date
    pay_date: date
    is_current: bool
    regular: Decimal
    overtime: Decimal
    total: Decimal
    weeks: list[PayWeek]
    shifts: list[PayShift]
    pay: PayEstimate | None

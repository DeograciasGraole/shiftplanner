# Année des dates du classeur : les feuilles n'écrivent souvent que « 12/29 », « 1/5 »
from datetime import date
from io import BytesIO

from openpyxl import Workbook

from app.services.schedule_import import parse_schedule_workbook


def sheet(weeks: list[list[str]]) -> bytes:
    """Une feuille AMHERST, une semaine par liste de 7 dates, un shift 7-3 par jour."""
    wb = Workbook()
    ws = wb.active
    ws.title = "AMHERST"
    for days in weeks:
        top = ws.max_row + 1 if ws.max_row > 1 else 1
        ws.cell(top, 3, "INDIVIDUAL")
        for i, d in enumerate(days):
            ws.cell(top, 4 + i, d)
        ws.cell(top + 1, 1, "7-3")
        ws.cell(top + 1, 3, "CD")
        for i in range(7):
            ws.cell(top + 1, 4 + i, "Alex")
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def dates(data: bytes) -> list[date]:
    return sorted(s.date for s in parse_schedule_workbook(data).shifts)


def test_sheet_starting_in_late_december_belongs_to_the_previous_year():
    got = dates(sheet([
        ["12/29", "12/30", "12/31", "1/1", "1/2", "1/3", "1/4"],
        ["1/5", "1/6", "1/7", "1/8", "1/9", "1/10", "1/11"],
    ]))
    assert got[0] == date(2025, 12, 29)
    assert got[3] == date(2026, 1, 1)
    assert got[-1] == date(2026, 1, 11)


def test_a_mistyped_year_later_in_the_sheet_does_not_move_the_house():
    got = dates(sheet([
        ["1/5", "1/6", "1/7", "1/8", "1/9", "1/10", "1/11"],
        ["1/19", "1/20", "1/21", "1/22", "1/23", "1/24/2025", "1/25"],
        ["1/26", "1/27", "1/28", "1/29", "1/30", "1/31", "2/1"],
    ]))
    assert all(d.year == 2026 for d in got)
    assert got[-1] == date(2026, 2, 1)


def test_year_written_on_the_first_date_is_used():
    got = dates(sheet([
        ["1/4/2027", "1/5", "1/6", "1/7", "1/8", "1/9", "1/10"],
        ["12/27", "12/28", "12/29", "12/30", "12/31", "1/1", "1/2"],
    ]))
    assert got[0] == date(2027, 1, 4)
    assert got[-1] == date(2028, 1, 2)


def test_a_december_sheet_stays_in_the_base_year():
    got = dates(sheet([
        ["12/14", "12/15", "12/16", "12/17", "12/18", "12/19", "12/20"],
        ["12/21", "12/22", "12/23", "12/24", "12/25", "12/26", "12/27"],
    ]))
    assert got[0] == date(2026, 12, 14) and got[-1] == date(2026, 12, 27)

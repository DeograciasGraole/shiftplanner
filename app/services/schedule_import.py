# Lit le classeur Excel « NH Schedules » (une feuille par maison) et en tire une liste
# de shifts. Version Python du lecteur du panel admin de Shifty (schedule_import.js).
# Les feuilles n'ont pas toutes la même mise en page : une ligne de dates donne les
# colonnes des jours, l'horaire (7-3, 3-11, 11-7) est dans une colonne à gauche
# (souvent fusionnée), le rôle / l'individu juste avant les jours.
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from io import BytesIO

from openpyxl import load_workbook

# Nom de feuille → mot à chercher dans le nom de la maison (par exemple « Amherst House »)
SHEET_SITES = {
    "AMHERST": "amherst",
    "BRIDGE": "bridge",
    "BROWN RIDGE": "brown ridge",
    "CLOUGH MILL": "clough mill",
    "LUCAS": "lucas",
    "ROBLIN": "roblin",
    "HOIT": "hoit",
    "STACK": "stack",
}

SHIFT_LABELS = [
    (re.compile(r"^\s*7\s*a?\s*-\s*3", re.I), "day"),
    (re.compile(r"^\s*3\s*p?\s*-\s*11", re.I), "evening"),
    (re.compile(r"^\s*11\s*p?\s*-\s*7", re.I), "overnight"),
]
DATE_RE = re.compile(r"^\s*(\d{1,2})\s*[/-]\s*(\d{1,2})(?:\s*/\s*(\d{2,4}))?\s*$")
# Cases qui ne désignent personne (« TEAM L » = TEAM LEAD coupé dans l'Excel)
SKIP_VALUES = re.compile(r"^(blocked|team\s*l(ead)?|lead|tl|master|n/?a|-+|x|closed|off)$", re.I)
NOT_ROLES = re.compile(
    r"^(individual|from master|week of.*|monday|tuesday|wednesday|thursday|friday|saturday|sunday)$", re.I
)
NOT_NAMES = re.compile(r"\b(work|trained|meds?|called|cover|off|pto|shift)\b", re.I)


@dataclass
class ParsedShift:
    sheet: str
    site_key: str
    date: date
    shift_type: str
    individual: str
    staff_name: str
    is_open: bool


@dataclass
class ParsedWorkbook:
    shifts: list[ParsedShift] = field(default_factory=list)
    sheets: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def shift_of(value) -> str | None:
    text = "" if value is None else str(value).strip()
    for regex, kind in SHIFT_LABELS:
        if regex.search(text):
            return kind
    return None


def clean_name(raw) -> str:
    """Nom propre : espaces normalisés, sans le repère « (TL) » / « TL »."""
    text = re.sub(r"\(.*?\)", " ", str(raw or ""))
    text = re.sub(r"\bTL\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def split_cell(raw) -> list[tuple[str, bool]]:
    """Découpe une case en shifts : « Alex, Sam G, Open » → 3 entrées (nom, open?)."""
    out: list[tuple[str, bool]] = []
    for part in re.split(r"[,;\n]+", str(raw or "")):
        value = part.strip()
        if not value or SKIP_VALUES.match(value):
            continue
        if re.fullmatch(r"open", value, re.I):
            out.append(("", True))
            continue
        name = clean_name(value)
        # Les notes (« Med trained », phrases avec des chiffres) ne sont pas des noms
        if not name or len(name) > 30 or re.search(r"\d", name) or NOT_NAMES.search(name):
            continue
        out.append((name, False))
    return out


def _text(cell) -> str:
    """Texte de la case tel qu'Excel l'affiche : « 11-7 » tapé dans une case devient
    une date (7 novembre) mais reste affiché « 11-7 », et c'est l'horaire de nuit."""
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        fmt = (cell.number_format or "").lower()
        sep = "-" if "-" in fmt else "/"
        if "yy" in fmt:
            return f"{value.month}{sep}{value.day}{sep}{value.year}"
        return f"{value.month}{sep}{value.day}"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def parse_schedule_workbook(data: bytes, from_date: date | None = None) -> ParsedWorkbook:
    wb = load_workbook(BytesIO(data), data_only=True)
    result = ParsedWorkbook()

    for ws in wb.worksheets:
        sheet_name = ws.title
        site_key = SHEET_SITES.get(sheet_name.strip().upper())
        if not site_key:
            continue  # On Call, VR… ne sont pas des plannings de maison

        rows = [[_text(c) for c in row] for row in ws.iter_rows()]

        # Libellés d'horaire fusionnés : ligne → (type, début, fin), lignes comptées depuis 0
        merged_label: dict[int, tuple[str, int, int]] = {}
        for rng in ws.merged_cells.ranges:
            if rng.min_col - 1 > 3:
                continue
            kind = shift_of(_text(ws.cell(rng.min_row, rng.min_col)))
            if not kind:
                continue
            for r in range(rng.min_row - 1, rng.max_row):
                merged_label[r] = (kind, rng.min_row - 1, rng.max_row - 1)

        year, last_month, weeks, count = 2026, 0, 0, 0
        first: date | None = None
        last: date | None = None

        def label_in(r: int, up_to: int) -> str | None:
            for c in range(min(up_to, len(rows[r]))):
                kind = shift_of(rows[r][c])
                if kind:
                    return kind
            return None

        # Une semaine = une ligne de dates + les lignes de shifts en dessous
        blocks: list[dict] = []
        block = None
        for r, row in enumerate(rows):
            date_cells = [
                (c, m) for c, v in enumerate(row)
                if (m := DATE_RE.match(v)) and not shift_of(v)
            ]
            if len(date_cells) >= 5:
                cols = []
                prev: date | None = None
                for c, m in date_cells[:7]:
                    month, day = int(m.group(1)), int(m.group(2))
                    # L'année vient de la toute première date de la feuille : écrite (« 1/4/2026 »),
                    # sinon 2026, ou 2025 si la première semaine passe de décembre à janvier (12/29 → 1/4).
                    # Ensuite, seul le passage décembre → janvier change d'année : une année tapée
                    # plus bas (faute de frappe « 1/24/2025 ») ne décale plus toute la maison.
                    if not last_month:
                        if m.group(3):
                            year = 2000 + int(m.group(3)) if len(m.group(3)) == 2 else int(m.group(3))
                        elif month == 12 and any(int(x.group(1)) == 1 for _, x in date_cells[:7]):
                            year -= 1
                    elif month < last_month - 6:
                        year += 1
                    last_month = month
                    try:
                        d = date(year, month, day)
                    except ValueError:
                        d = prev + timedelta(days=1) if prev else None
                    # Faute de frappe dans une case (« 11-3 » pour 11/3) : on suit la suite des jours
                    if prev and d and (d - prev).days != 1:
                        d = prev + timedelta(days=1)
                    if d is None:
                        continue
                    cols.append((c, d))
                    prev = d
                if not cols:
                    continue
                block = {"day_cols": cols, "header_label": None, "rows": []}
                blocks.append(block)
                weeks += 1
                continue
            if block is None:
                continue

            first_day = block["day_cols"][0][0]
            last_day = block["day_cols"][-1][0]
            pre = [v.strip() for v in row[:first_day]]
            days = [v.strip() for v in row[first_day:last_day + 1]]
            explicit = label_in(r, first_day)
            merged = merged_label.get(r)

            # Ligne d'en-tête (jours de la semaine) : peut porter l'horaire du groupe suivant
            if any(re.fullmatch(r"monday|individual", v, re.I) for v in pre) or any(
                re.fullmatch(r"monday", v, re.I) for v in days
            ):
                if explicit:
                    block["header_label"] = explicit
                continue
            if any(re.match(r"(program mgr|residential? mgr|residental mgr)", v, re.I) for v in pre):
                continue  # pas un shift DSP

            # Rôle / individu : dernière case remplie avant les jours, qui n'est pas un horaire
            role = next((v for v in reversed(pre) if v and not shift_of(v) and not NOT_ROLES.match(v)), "")
            if not role:
                continue  # notes sous le planning
            block["rows"].append({"r": r, "role": re.sub(r"\s+", " ", role), "explicit": explicit, "merged": merged})

        # Groupes d'horaire : une nouvelle série de rôles (le rôle qui ouvrait le groupe
        # revient), un libellé fusionné qui commence, ou un libellé différent.
        def is_helper(role: str) -> bool:
            return bool(re.search(r"team lead|float|flex|^tl$", role, re.I))

        for blk in blocks:
            groups: list[dict] = []
            g = None
            for row in blk["rows"]:
                key = row["role"].lower()
                label = row["merged"][0] if row["merged"] else row["explicit"]
                starts_merge = bool(row["merged"]) and row["merged"][1] == row["r"]
                new_series = g is not None and g["key"] and key == g["key"] and g["prev_key"] != key
                conflict = g is not None and label and g["label"] and label != g["label"]
                if g is None or starts_merge or new_series or conflict:
                    g = {"key": None, "prev_key": None, "label": None, "rows": []}
                    groups.append(g)
                if not g["key"] and not is_helper(row["role"]):
                    g["key"] = key
                if label and not g["label"]:
                    g["label"] = label
                g["prev_key"] = key
                g["rows"].append(row)
            if groups and not groups[0]["label"] and blk["header_label"]:
                groups[0]["label"] = blk["header_label"]

            order = ["day", "evening", "overnight"]
            before = count
            for i, grp in enumerate(groups):
                kind = grp["label"] or order[min(i, 2)]
                for row in grp["rows"]:
                    for c, d in blk["day_cols"]:
                        if from_date and d < from_date:
                            continue
                        cell = rows[row["r"]][c] if c < len(rows[row["r"]]) else ""
                        for staff_name, is_open in split_cell(cell):
                            result.shifts.append(ParsedShift(
                                sheet=sheet_name, site_key=site_key, date=d, shift_type=kind,
                                individual=row["role"], staff_name=staff_name, is_open=is_open,
                            ))
                            count += 1
                            first = d if first is None or d < first else first
                            last = d if last is None or d > last else last
            # Semaine sans rôles ni horaires : impossible de savoir qui fait quel shift
            monday = blk["day_cols"][0][1]
            if count == before and (not from_date or monday >= from_date):
                result.warnings.append(f"{sheet_name}: week of {monday} skipped (no shift times or roles in the sheet)")

        if not weeks:
            result.warnings.append(f"{sheet_name}: no week with dates found")
        result.sheets.append({
            "sheet": sheet_name, "site_key": site_key, "weeks": weeks, "shifts": count,
            "from": first.isoformat() if first else None, "to": last.isoformat() if last else None,
        })
    return result

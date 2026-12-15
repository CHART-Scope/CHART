"""Read CEEW's VRA workbook into VRA upload rows.

CEEW (Council on Energy, Environment and Water) leads the vulnerability and
risk assessment for Madhya Pradesh and shares its workbook with CHART. The
Hazard, Exposure, Sensitivity and Adaptive Capacity tabs each hold one column
per indicator (CEEW's code in row 2, name in row 3, source in row 7, "In
composite" flag in row 6 of the next column) and one row per district from
row 8. This module turns the columns marked "In composite" into the rows the
VRA upload accepts, keyed by CHART's catalogue codes (``ceew_ref``) and
CHART's district codes.

No database or FastAPI imports: :mod:`chart.vra.load` and the pipeline's
``build.py`` both call :func:`read_rows`.
"""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path

import openpyxl

CATALOGUE = Path(__file__).with_name("catalogue.json")
TABS = ("Hazard", "Exposure", "Sensitivity", "Adaptive Capacity")
FIRST, LAST = 8, 62  # CEEW's district rows
#: CEEW's district names that differ from CHART's boundary names.
RENAMES = {
    "Khandwa": "East Nimar",
    "Khargone": "West Nimar",
    "Narsinghpur": "Narsimhapur",
    "Narmadapuram": "Hoshangabad",
}
#: Districts formed in 2023 with no CHART boundary yet; their rows are left out.
NO_BOUNDARY = frozenset({"Maihar", "Mauganj", "Pandhurna"})
#: Years CEEW's name and source leave out.
VINTAGES = {"H2.7": "2015-2024"}
SOURCE = "CEEW VRA workbook shared with CHART"
SOURCE_URL = "https://www.ceew.in/"
COLUMNS = [
    "area_code", "area_name", "indicator_code", "value", "vintage",
    "source_name", "source_url", "notes",
]  # fmt: skip


class WorkbookError(ValueError):
    """The workbook names an indicator or district CHART does not know."""


def norm(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


def vintage(ref: str, name: str, source: str) -> str:
    """The first year or range in CEEW's indicator name, else the latest year
    its source names (a dated note in the source is not a data year)."""

    if ref in VINTAGES:
        return VINTAGES[ref]
    found = re.findall(r"(?:19|20)\d\d(?:\s*[–-]\s*(?:19|20)?\d\d)?", name)
    if found:
        return found[0].replace(" ", "").replace("–", "-")
    years = re.findall(r"\b(?:19|20)\d\d\b", re.sub(r"\d+ \w+ 20\d\d", "", source))
    return max(years) if years else "unknown"


def included_columns(sheet) -> list[tuple[int, str, str, str]]:
    """(column, CEEW code, indicator name, source) for indicators in the composite."""

    out = []
    for col in range(2, sheet.max_column + 1):
        code = sheet.cell(2, col).value
        if (
            code
            and not str(code).endswith("_Norm")
            and sheet.cell(6, col + 1).value == "Yes"
        ):
            out.append(
                (
                    col,
                    str(code),
                    str(sheet.cell(3, col).value),
                    str(sheet.cell(7, col).value),
                )
            )
    return out


def catalogue_codes() -> dict[str, str]:
    """CEEW code -> CHART catalogue code."""

    items = json.loads(CATALOGUE.read_text())["indicators"]
    return {i["ceew_ref"]: i["code"] for i in items if i.get("ceew_ref")}


def load_districts(path: Path) -> dict[str, dict]:
    """CHART's district list (``name``, ``area_code``...) keyed by normalised name."""

    with Path(path).open(newline="") as handle:
        return {norm(row["name"]): row for row in csv.DictReader(handle)}


def chart_district(districts: dict[str, dict], ceew_name: str) -> dict | None:
    return districts.get(norm(RENAMES.get(ceew_name, ceew_name)))


def read_rows(
    workbook_path: Path, districts: dict[str, dict], codes: dict[str, str]
) -> list[dict[str, str]]:
    """Upload rows for every numeric cell of every "In composite" indicator.

    Raises :class:`WorkbookError` when an indicator has no catalogue code or a
    district (other than the three without a boundary) has no CHART match, so
    a changed workbook never loads half-way.
    """

    workbook = openpyxl.load_workbook(workbook_path, data_only=True)
    rows: list[dict[str, str]] = []
    skipped: set[str] = set()
    unmapped: list[str] = []
    for tab in TABS:
        sheet = workbook[tab]
        for col, ref, name, source in included_columns(sheet):
            if ref not in codes:
                unmapped.append(ref)
                continue
            for r in range(FIRST, LAST + 1):
                district, value = sheet.cell(r, 1).value, sheet.cell(r, col).value
                if not district or not isinstance(value, (int, float)):
                    continue
                match = chart_district(districts, str(district).strip())
                if match is None:
                    skipped.add(str(district).strip())
                    continue
                rows.append({
                    "area_code": match["area_code"], "area_name": match["name"],
                    "indicator_code": codes[ref], "value": repr(float(value)),
                    "vintage": vintage(ref, name, source), "source_name": SOURCE,
                    "source_url": SOURCE_URL, "notes": f"CEEW {ref}: {source}"[:500],
                })  # fmt: skip
    if unmapped:
        raise WorkbookError(
            f"CEEW indicators missing from the catalogue (add them first): {unmapped}"
        )
    unknown = sorted(skipped - NO_BOUNDARY)
    if unknown:
        raise WorkbookError(f"Districts with no CHART match: {unknown}")
    return rows


def rows_to_csv(rows: list[dict[str, str]]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()

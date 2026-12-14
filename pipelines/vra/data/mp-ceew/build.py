"""Build the Madhya Pradesh VRA upload from CEEW's VRA workbook.

CEEW (Council on Energy, Environment and Water) leads the vulnerability and
risk assessment for Madhya Pradesh and shares its workbook with CHART. This
script reads every indicator CEEW marks "In composite" on the Hazard,
Exposure, Sensitivity and Adaptive Capacity tabs and writes:

- ``mp_ceew_vra.csv``: the VRA upload (raw values as CEEW lists them,
  CHART's catalogue codes via ``ceew_ref``, CHART's district codes).
- ``expected.csv`` (with ``--expected``): CEEW's own composite for the same
  districts, recalculated by LibreOffice from the workbook's formulas, which
  the E2E test compares CHART's run against.

Districts:

- Renamed districts are matched to CHART's names (``RENAMES``).
- Maihar, Mauganj and Pandhurna (formed 2023) have no CHART boundary yet, so
  their rows are left out. ``--expected`` blanks them in a copy of the
  workbook before recalculating, so both sides score the same districts.

    uv run --with openpyxl python pipelines/vra/data/mp-ceew/build.py \\
        "path/to/CEEW - VRA data extraction.xlsx" [--expected]
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import openpyxl

HERE = Path(__file__).parent
REPO = HERE.parents[3]
CATALOGUE = REPO / "core" / "chart" / "vra" / "catalogue.json"
DISTRICTS = HERE / "chart_districts.csv"
OUTPUT = HERE / "mp_ceew_vra.csv"
EXPECTED = HERE / "expected.csv"
SOFFICE = "/Applications/LibreOffice.app/Contents/MacOS/soffice"

TABS = ("Hazard", "Exposure", "Sensitivity", "Adaptive Capacity")
FIRST, LAST = 8, 62  # CEEW's district rows
RENAMES = {
    "Khandwa": "East Nimar",
    "Khargone": "West Nimar",
    "Narsinghpur": "Narsimhapur",
    "Narmadapuram": "Hoshangabad",
}
NO_BOUNDARY = {"Maihar", "Mauganj", "Pandhurna"}
#: Years CEEW's name and source leave out.
VINTAGES = {"H2.7": "2015-2024"}
SOURCE = "CEEW VRA workbook shared with CHART"
SOURCE_URL = "https://www.ceew.in/"
COLUMNS = [
    "area_code", "area_name", "indicator_code", "value", "vintage",
    "source_name", "source_url", "notes",
]  # fmt: skip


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
        if code and not str(code).endswith("_Norm") and sheet.cell(6, col + 1).value == "Yes":
            out.append((col, str(code), str(sheet.cell(3, col).value), str(sheet.cell(7, col).value)))
    return out


def chart_district(districts: dict, ceew_name: str):
    return districts.get(norm(RENAMES.get(ceew_name, ceew_name)))


def build_upload(workbook_path: str, districts: dict) -> None:
    codes = {i["ceew_ref"]: i["code"] for i in json.loads(CATALOGUE.read_text())["indicators"]}
    workbook = openpyxl.load_workbook(workbook_path, data_only=True)
    rows, skipped, unmapped = [], set(), []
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
        raise SystemExit(f"CEEW indicators missing from the catalogue (add them first): {unmapped}")
    if skipped - NO_BOUNDARY:
        raise SystemExit(f"Districts with no CHART match: {sorted(skipped - NO_BOUNDARY)}")
    with OUTPUT.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{OUTPUT.name}: {len(rows)} rows, {len({r['area_code'] for r in rows})} districts, "
          f"{len({r['indicator_code'] for r in rows})} indicators with data; left out {sorted(skipped)}")


def build_expected(workbook_path: str, districts: dict) -> None:
    """CEEW's composite for CHART's districts, from the workbook's own formulas."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "blanked.xlsx"
        workbook = openpyxl.load_workbook(workbook_path)
        for tab in TABS:
            sheet = workbook[tab]
            for r in range(FIRST, LAST + 1):
                if str(sheet.cell(r, 1).value or "").strip() in NO_BOUNDARY:
                    for col, *_ in included_columns(sheet):
                        sheet.cell(r, col).value = None
        workbook.calculation.fullCalcOnLoad = True
        workbook.save(copy)
        out = Path(tmp) / "out"
        subprocess.run([SOFFICE, "--headless", "--calc", "--convert-to", "xlsx", "--outdir", str(out), str(copy)],
                       check=True, capture_output=True)  # fmt: skip
        sheet = openpyxl.load_workbook(out / copy.name, data_only=True)["VRA Composite"]
        rows = []
        for r in range(FIRST, LAST + 1):
            name = str(sheet.cell(r, 1).value or "").strip()
            match = chart_district(districts, name)
            if match is None:
                continue
            h, e, s, ac, v, _vn, _vr, risk, risk_norm, rank = (sheet.cell(r, c).value for c in range(2, 12))
            rows.append({"area_code": match["area_code"], "area_name": match["name"], "hazard": h, "exposure": e,
                         "sensitivity": s, "adaptive_capacity": ac, "vulnerability_ratio": v,
                         "risk_index": risk, "risk": risk_norm, "rank": rank})  # fmt: skip
    with EXPECTED.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{EXPECTED.name}: {len(rows)} districts from CEEW's formulas")


def main(argv: list[str]) -> None:
    if not argv or argv[0].startswith("-"):
        raise SystemExit(__doc__)
    districts = {norm(r["name"]): r for r in csv.DictReader(DISTRICTS.open())}
    build_upload(argv[0], districts)
    if "--expected" in argv:
        if not shutil.which(SOFFICE) and not Path(SOFFICE).exists():
            raise SystemExit(f"LibreOffice not found at {SOFFICE}")
        build_expected(argv[0], districts)


if __name__ == "__main__":
    main(sys.argv[1:])

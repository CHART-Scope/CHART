"""Rebuild the files derived from CEEW's VRA workbook.

CEEW's workbook is partner data and is never committed. Keep it, and the
files this script writes next to it, in the private partner-data folder
(``$CHART_PARTNER_DATA/mp-ceew``; see README.md).

The workbook is read by ``chart.vra.workbook`` (the same reader the
``chart-load-vra`` command uses). This script writes:

- ``mp_ceew_vra.csv``: the VRA upload (raw values as CEEW lists them,
  CHART's catalogue codes via ``ceew_ref``, CHART's district codes), kept so
  the upload can be checked in and diffed between workbook versions.
- ``expected.csv`` (with ``--expected``): CEEW's own composite for the same
  districts, recalculated by LibreOffice from the workbook's formulas, which
  the E2E tests compare CHART's run against. Maihar, Mauganj and Pandhurna
  have no CHART boundary, so they are blanked in a copy of the workbook
  before recalculating and both sides score the same 52 districts.

    PYTHONPATH=core .venv/bin/python pipelines/vra/data/mp-ceew/build.py \\
        "$CHART_PARTNER_DATA/mp-ceew/ceew_vra_workbook_2026-11-24.xlsx" [--expected]

To load the workbook into CHART, use ``make vra-load WORKBOOK=<path>``.
"""

from __future__ import annotations

import csv
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import openpyxl

from chart.vra.workbook import (
    FIRST,
    LAST,
    NO_BOUNDARY,
    TABS,
    catalogue_codes,
    chart_district,
    included_columns,
    load_districts,
    read_rows,
    rows_to_csv,
)

HERE = Path(__file__).parent
DISTRICTS = HERE / "chart_districts.csv"
SOFFICE = "/Applications/LibreOffice.app/Contents/MacOS/soffice"


def build_upload(workbook_path: str, districts: dict) -> None:
    output = Path(workbook_path).parent / "mp_ceew_vra.csv"
    rows = read_rows(Path(workbook_path), districts, catalogue_codes())
    output.write_text(rows_to_csv(rows))
    print(
        f"{output.name}: {len(rows)} rows, {len({r['area_code'] for r in rows})} districts, "
        f"{len({r['indicator_code'] for r in rows})} indicators with data"
    )


def build_expected(workbook_path: str, districts: dict) -> None:
    expected = Path(workbook_path).parent / "expected.csv"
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
            h, e, s, ac, v, _vn, _vr, risk, risk_norm, rank = (
                sheet.cell(r, c).value for c in range(2, 12)
            )
            rows.append({"area_code": match["area_code"], "area_name": match["name"], "hazard": h, "exposure": e,
                         "sensitivity": s, "adaptive_capacity": ac, "vulnerability_ratio": v,
                         "risk_index": risk, "risk": risk_norm, "rank": rank})  # fmt: skip
    with expected.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{expected.name}: {len(rows)} districts from CEEW's formulas")


def main(argv: list[str]) -> None:
    if not argv or argv[0].startswith("-"):
        raise SystemExit(__doc__)
    districts = load_districts(DISTRICTS)
    build_upload(argv[0], districts)
    if "--expected" in argv:
        if not shutil.which(SOFFICE) and not Path(SOFFICE).exists():
            raise SystemExit(f"LibreOffice not found at {SOFFICE}")
        build_expected(argv[0], districts)


if __name__ == "__main__":
    main(sys.argv[1:])

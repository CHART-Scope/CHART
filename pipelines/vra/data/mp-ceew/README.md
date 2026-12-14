# Madhya Pradesh VRA from CEEW's workbook

CEEW (Council on Energy, Environment and Water) leads the vulnerability and
risk assessment for Madhya Pradesh and shares its workbook with CHART, with
permission. Credit CEEW wherever these values are shown. The workbook itself
is not committed.

- `mp_ceew_vra.csv`: the VRA upload. Every indicator CEEW marks "In
  composite" on the Hazard, Exposure, Sensitivity and Adaptive Capacity tabs,
  as raw values in CEEW's units, mapped to CHART's catalogue codes through
  `ceew_ref` and to CHART's district codes (`chart_districts.csv`).
- `expected.csv`: CEEW's own composite (H, E, S, AC, vulnerability, risk,
  rank) for the same 52 districts, recalculated by LibreOffice from the
  workbook's formulas. The E2E test compares CHART's run with it.
- Renamed to CHART's names: Khandwa → East Nimar, Khargone → West Nimar,
  Narsinghpur → Narsimhapur, Narmadapuram → Hoshangabad.
- Maihar, Mauganj and Pandhurna (formed 2023) have no CHART boundary yet:
  their rows are left out, and blanked in the copy used for `expected.csv`,
  so both sides rank the same 52 districts.

Built from the draft of 24 Nov 2026: 22 of CEEW's 55 indicators have values
(hazard 11 of 11, exposure 3 of 5, sensitivity 7 of 18, adaptive capacity 1
of 21).

Rebuild when CEEW sends a new workbook (LibreOffice is needed for
`--expected`):

    uv run --with openpyxl python pipelines/vra/data/mp-ceew/build.py \
        "path/to/CEEW - VRA data extraction.xlsx" --expected

A CEEW indicator missing from `core/chart/vra/catalogue.json` stops the build:
add it there first. Then load and score every district:

    POST /vra/geo-in-madhya-pradesh/values?level=district   (mp_ceew_vra.csv)
    POST /vra/geo-in-madhya-pradesh/runs?level=district

or upload it in Settings › Data › Vulnerability indicators.

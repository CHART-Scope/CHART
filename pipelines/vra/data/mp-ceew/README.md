# Madhya Pradesh VRA from CEEW's workbook

CEEW (Council on Energy, Environment and Water) leads the vulnerability and
risk assessment for Madhya Pradesh and shares its workbook with CHART, with
permission. Credit CEEW wherever these values are shown.

**CEEW's workbook is partner data. It is never committed to this repository**,
and neither is anything built from it. `.gitignore` refuses `.xlsx` files and
the two derived CSVs.

## What is here

- `chart_districts.csv`: CHART's own 52 district codes and names. CEEW's
  names that differ are mapped in `chart.vra.workbook` (Khandwa → East Nimar,
  Khargone → West Nimar, Narsinghpur → Narsimhapur, Narmadapuram →
  Hoshangabad). Maihar, Mauganj and Pandhurna (formed 2023) have no CHART
  boundary yet and are left out.
- `build.py`: rebuilds the derived files from a workbook.

## What is kept privately

In the private models bucket under `partner-data/mp-ceew/`, and on your
machine in a folder outside the repository that `CHART_PARTNER_DATA` points
at (`$CHART_PARTNER_DATA/mp-ceew/`):

- `ceew_vra_workbook_2026-11-24.xlsx`: CEEW's workbook, draft of 24 Nov 2026.
- `mp_ceew_vra.csv`: the upload the workbook reads as, kept so a new workbook
  can be diffed.
- `expected.csv`: CEEW's own composite for the same 52 districts,
  recalculated by LibreOffice from the workbook's formulas. The E2E tests
  compare CHART's run with it.

The tests that need these files are skipped when `CHART_PARTNER_DATA` is not
set.

## Loading

    export CHART_PARTNER_DATA=~/chart-partner-data
    make vra-load

It refuses a workbook that names an indicator missing from
`core/chart/vra/catalogue.json` or a district CHART does not know, and exits
non-zero if any row is rejected.

When CEEW sends a new workbook, save it in the private folder under a dated
name and upload it to the bucket, then rebuild the derived files
(LibreOffice is needed for `--expected`):

    PYTHONPATH=core .venv/bin/python pipelines/vra/data/mp-ceew/build.py \
        "$CHART_PARTNER_DATA/mp-ceew/<new workbook>.xlsx" --expected

and point `WORKBOOK` in the Makefile and in `core/tests/test_vra_api.py` at
it.

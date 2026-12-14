# Madhya Pradesh VRA from CEEW's workbook

CEEW (Council on Energy, Environment and Water) leads the vulnerability and
risk assessment for Madhya Pradesh and shares its workbook with CHART, with
permission. Credit CEEW wherever these values are shown.

- `ceew_vra_workbook_2026-11-24.xlsx`: CEEW's workbook, draft of 24 Nov
  2026. The Hazard, Exposure, Sensitivity and Adaptive Capacity tabs hold
  one column per indicator and one row per district; `VRA Composite` holds
  CEEW's own scores and ranks.
- `chart_districts.csv`: CHART's 52 district codes and names. CEEW's names
  that differ are mapped in `chart.vra.workbook` (Khandwa → East Nimar,
  Khargone → West Nimar, Narsinghpur → Narsimhapur, Narmadapuram →
  Hoshangabad). Maihar, Mauganj and Pandhurna (formed 2023) have no CHART
  boundary yet and are left out.
- `mp_ceew_vra.csv`: the upload the workbook reads as, kept so a new
  workbook can be diffed. 22 of CEEW's 55 indicators have values (hazard 11
  of 11, exposure 3 of 5, sensitivity 7 of 18, adaptive capacity 1 of 21).
- `expected.csv`: CEEW's own composite (H, E, S, AC, vulnerability, risk,
  rank) for the same 52 districts, recalculated by LibreOffice from the
  workbook's formulas with the three unmapped districts blanked. The E2E
  tests compare CHART's run with it.

Load the workbook and run the assessment (one command, any environment):

    make vra-load WORKBOOK=pipelines/vra/data/mp-ceew/ceew_vra_workbook_2026-11-24.xlsx

It refuses a workbook that names an indicator missing from
`core/chart/vra/catalogue.json` or a district CHART does not know, and exits
non-zero if any row is rejected.

When CEEW sends a new workbook: commit it here under a dated name, then
refresh the committed files (LibreOffice is needed for `--expected`):

    PYTHONPATH=core .venv/bin/python pipelines/vra/data/mp-ceew/build.py \
        pipelines/vra/data/mp-ceew/<new workbook>.xlsx --expected

and point `WORKBOOK` in the Makefile and `WORKBOOK` in
`core/tests/test_vra_api.py` at it.

# VRA module

The vulnerability and resilience assessment scores the child areas of a frame
geography (Madhya Pradesh's districts) on hazard, exposure, sensitivity and
adaptive capacity, and combines them into a risk score with a class, a rank
and the indicators that drive it, using CEEW's method.

| File                      | Role                                                                                                                                                                                                                                                                                                                             |
| ------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `catalogue.json`          | CEEW's indicators: component, category, unit, direction relative to risk (+1 more is worse), status, rationale, CEEW code (`ceew_ref`), value rules and an optional `weight` (default 1). Synced into `vra_indicator` on API start, at setup, and on first use; indicators no longer listed are marked dropped and never scored. |
| `scoring.py`              | CEEW's method (`ceew-v1`) as pure functions (no FastAPI, worker or database).                                                                                                                                                                                                                                                    |
| `service.py`              | Frame and areas, CSV validation and upserts, runs, reads.                                                                                                                                                                                                                                                                        |
| `routes.py`, `schemas.py` | Thin `/vra/...` endpoints and their response shapes.                                                                                                                                                                                                                                                                             |

## Method (`ceew-v1`)

CHART uses CEEW's vulnerability and risk method, exactly as in CEEW's VRA
workbook, so planners see the same district scores in both. Credit CEEW
wherever the scores are shown.

1. Universe: the frame's child areas, framed like the dashboard map (a leaf
   is framed on its siblings). With `?level=<level>` on the upload, template,
   coverage and run endpoints, it is every area of that level beneath the
   frame instead (`level=district` on Madhya Pradesh: all 52 districts,
   ranked together). The run records `comparison_level`; reads for a child
   frame use the newest run that scored those areas.
2. Each included indicator is min-max scaled across the areas that have it:
   (x − min) / (max − min), or (max − x) / (max − min) where it runs against
   its component. A constant indicator scores 1. Missing values stay missing.
   Hazard, exposure and sensitivity scores point towards risk; adaptive
   capacity scores point towards capacity.
3. Component = weighted sum of the area's indicator scores (weights default
   to 1; CEEW's PCA weights go in the catalogue's `weight`), min-max scaled
   again across the areas. An area with none of a component's indicators has
   no score for it. As in the workbook, an indicator an area is missing adds
   nothing to its sum.
4. Vulnerability V = (S + 0.001) ÷ (AC + 0.01). Risk = (H + 0.001) ×
   (E + 0.001) × V, min-max scaled to 0–1. The run stores the unscaled V and
   risk index per area in `params.raw`; `vulnerability` and `risk` hold the
   scaled values.
5. Areas are ranked by risk (1 = highest) and split into five quantile
   classes (very_high, high, moderate, low, very_low). Drivers are up to
   three indicators scoring at least 0.8 towards risk.

Each run stores its parameters, weights, per-indicator bounds, class breaks,
an input hash (indicator directions, weights and every value and vintage
used) and an output hash, so the same inputs reproduce the same output hash.

Verification: `pipelines/vra/data/mp-ceew/build.py --expected` recalculates
CEEW's workbook with LibreOffice for CHART's 52 districts and writes
`expected.csv` next to the workbook; the E2E tests load the workbook
(through the upload and through `chart-load-vra`), run the assessment and
require every component, the risk score and the rank to match. The workbook
and both files are partner data kept outside the repository, so these tests
run only where `CHART_PARTNER_DATA` points at the private copy.

## Values

- Uploads: `POST /vra/{geography_id}/values` accepts UTF-8 CSV (at most 2 MB).
  The original eight columns remain supported:
  `area_code,area_name,indicator_code,value,vintage,source_name,source_url,notes`.
  Only `area_code,indicator_code,value,vintage` are required. Blank values are
  skipped, never converted to zero. Valid rows upsert on (indicator, area,
  vintage), so corrected files can be uploaded again. A mixed file saves valid
  rows and reports rejected physical line numbers; a file with no accepted
  rows records a failed ingestion and writes no indicator values. Uploading
  does not refresh the saved assessment: run the assessment after reviewing
  the import result.
- Settings → VRA provides one **Upload CSV** dialog: select all indicators or
  one indicator, preview its fields and value rules, optionally download the
  template, then choose a file and explicitly **Validate and upload**. File
  selection alone sends nothing. Results and corrections stay in the dialog.
  The upload accepts the same optional `indicator_code` query as the template.
  When selected, nonblank rows for other indicators are rejected; valid matching
  rows still save. Unknown, computed or dropped selections return
  `VRA_TEMPLATE_INDICATOR_INVALID` before any writes. Omitting the query permits
  all uploadable indicators. This is validation and import in one request, not
  a separate dry-run operation.
- Each entry in `catalogue.json` has a `value_schema` (numeric type, inclusive
  bounds, illustrative example and expected-value text). The catalogue and
  coverage APIs expose the same rules used for validation. Proportions use
  0–100, binary fields use 0/1, true counts are nonnegative integers, while
  averaged event rates may be fractional. Changes and temperatures can be
  signed; groundwater extraction stage can exceed 100%. All values must be
  finite. Rules are packaged with the catalogue and require no new DB schema.
- The template adds `indicator_name,unit,expected_values,example_value` as
  guidance columns. Actual `value` and `vintage` stay blank: examples are not
  observations. Download all uploadable indicators, or filter with
  `GET /vra/{geography_id}/template.csv?indicator_code=...`. Computed and
  dropped indicators cannot be uploaded. A supplied nonblank `unit` must
  match the catalogue; the other guidance columns do not become observations.
- Invalid/missing/duplicate headers and unrecoverable CSV quoting errors
  reject the entire file before any value or ingestion write. Quoting errors
  return `VRA_CSV_INVALID` with the physical line number; fix the file and retry.
  Wrong column counts, unknown/out-of-frame area codes, unknown indicators,
  duplicate keys within a file, invalid values and incompatible units return
  actionable errors. Validation checks structure and numeric rules, not the
  truth of a source, its denominator or its boundary crosswalk. Those still
  require review before import.
- Scoring uses the newest vintage per indicator and area. Missing values are
  never filled or treated as zero.

## Endpoints

Readers (risk reader roles and geography scope): `GET /vra/indicators`,
`GET /vra/{geography_id}/assessment`, `/map`, `/matrix`, `/areas/{area_geography_id}`.
Administrators (`chart_admin` and scope): `GET /vra/{geography_id}/coverage`,
`/template.csv`, `POST /vra/{geography_id}/values`, `POST /vra/{geography_id}/runs`.
Every geography-scoped route checks access to both the requested geography
and its resolved comparison frame. A leaf URL cannot widen a reader's scope
to its parent or siblings. Existing country-scoped administrator policy is
unchanged.

## Reading missing values and zero scores

Missing raw values are shown as **Missing**, absent scores as **Not scored**,
and zero scoreable coverage as **No usable data**. Raw data can exist but be
excluded because too few comparison areas have values or there is no spread.
A recorded zero remains zero.
A relative indicator score of zero can also correspond to a positive raw
value: it is the lower end of the risk-oriented comparison scale, not proof
of no underlying risk. Small positive values are displayed without rounding
them to zero. Scores describe the saved run; coverage describes available
inputs, so importing new data requires a new run to update scores.

Verification: `make e2e` includes live CSV upload and assessment regressions
against real Keycloak, HTTP, PostGIS and browser boundaries in root `e2e/`.
Existing `core/tests/test_vra_api.py` remains compatibility coverage.

## Data shared by CEEW

`chart.vra.workbook` reads CEEW's VRA workbook: every indicator CEEW marks
"In composite" on its four tabs, as CEEW lists it (raw values, CEEW's units,
the year in its name), mapped to the catalogue through `ceew_ref` and to
CHART's districts through `pipelines/vra/data/mp-ceew/chart_districts.csv`.
`make vra-load WORKBOOK=<xlsx>` (`chart-load-vra`) syncs the catalogue,
upserts the values at district level and stores a run in one step; it
refuses a workbook naming an indicator or district CHART does not know, and
exits non-zero when any row is rejected. Maihar, Mauganj and Pandhurna
(formed 2023) have no CHART boundary yet, so their rows are left out. The
current workbook is CEEW's draft of 24 Nov 2026. It is kept in private
storage, never in this repository; credit CEEW wherever these values are
shown.

## The Vulnerability page

`/vulnerability/<frame>` for anyone with VRA read access in their planning
area (the sidebar entry is hidden for now, `appNav.ts`). One view at a time:
**Risk** (the run's classes and ranks) or one component, **Hazard**,
**Exposure**, **Sensitivity** or **Adaptive capacity**, each split into the
same five equal groups by its score, as CEEW classes components. Adaptive
capacity reads the other way round, _Least able_ to _Most able_, darkest for
least able to cope. The summary card beside the title says how the areas
split by class under the view and which three lead.

The map names every area (small ones go unnamed) and colours it by the view's
class; hovering gives the class, the score and the rank. Beside it, the
ranking lists every area in the view's order with its class; unscored areas
stay at the foot and say so. Selecting an area, on the map or in the list,
puts it in the ranking's place: its risk class and rank, one sentence on its
components ("Very high hazard and sensitivity, high exposure, and among the
least able to cope"), four component rows, the indicators that stand out, and
the heat-health model's estimate for it when the model is published there.
**Why, and what to do** opens the score explained in the map's place
(`?view=why`): the formula as live tiles, each with a line on what it
measures and a reminder that every score is relative to the other areas
("very high" is the top fifth, not an absolute level); then the four
components as collapsible panels, each with its rank for that component,
the two strongest indicators, every valued indicator's full name, unit and
a bar against the other areas, and the action repository's published
actions for the place matched to the component (prepare for the hazards,
reduce exposure, protect those most sensitive, build adaptive capacity).
**Every indicator** opens the full drill-down below the map; **← Ranking**
goes back.

A frame's page follows its newest run: a state assessed at district level
shows its 52 districts on the map and in the ranking without the caller
naming the level (`_run_level`); a frame with only division-level runs
shows its divisions as before.

### Table view

A **Table view** button shows the same run as a workbook (`GET
/vra/{geography_id}/matrix`), laid out like the assessment spreadsheets:

- **Composite**: every area with its rank, class, risk score (0–100) and the
  hazard, exposure, sensitivity, adaptive capacity and vulnerability scores.
- **Hazard, Exposure, Sensitivity, Adaptive capacity**: areas as rows,
  included indicators as columns grouped by category, then the component
  score. **Values** shows each indicator in its unit; **Scores 0–1** shows the
  run's relative score, oriented so higher means more risk. A column the run
  left out says why (no data yet).

Columns sort (missing always last), an area's name opens its drill-down, and
**Download CSV** saves the sheet shown. A missing value is a dash, never zero.
Before any run the matrix holds the newest stored values, unscored.

### Link to the modelling estimates

When the heat-health model is published for the frame (the heat-outlook map
for low birth weight answers), a selected area's panel and drill-down carry
the model's share of low birth weight attributable to heat beside its
vulnerability. The two are never combined into one score: the model and the
assessment are kept separate, and the Planning center shows them side by
side.

The opened area also shows its model estimate. Without a published model the
page shows vulnerability alone. The VRA score never feeds the model, and the
model never changes the VRA score; Priority is a display-only overlay.

## Explaining an indicator

On the Vulnerability page each indicator name opens "About this data": the
catalogue rationale and expected values, the area's value and vintage, its
relative score and contribution with how scaling works, its source, method and
caveats, and, when missing, why and how it gets filled.

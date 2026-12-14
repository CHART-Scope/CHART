# Plan: one way to make estimates, one climate contract, a steadier Dagster

Status: draft, December 2026. Branch `feat/unify-estimates`.

## Why

CHART gives Kenya and India their heat-health estimates in two different
ways, keeps the results in two places, and runs background jobs that fail
for normal reasons. Each new country, outcome or model release costs more
than it should, and the live system is harder to trust than it needs to be.

The aim is one standard for both countries:

- the modeller publishes a model release;
- CHART evaluates it in Python for every observed and forecast month;
- results are stored once, in one shape;
- the dashboard reads only that.

No model is fitted in CHART, and no estimate is computed when a page opens.

## How it works today

| | Kenya | Madhya Pradesh |
| --- | --- | --- |
| Observed months | Python curves from the release (`heat_outlook/dlnm.py`, `calibration.json`) | R server via prediction requests, stored in `prediction_result` (`heat_outlook/observed_stored.py`) |
| Forecast (6 months) | Python, at build time (`climate/seasonal_scoring.py`) | R server, at build time (same file, `_live` branch) |
| Projections | Modeller's tables, published to S3 | Modeller's tables, published to S3 |
| Climate input | ERA5 0.25° monthly area means | Same |

Problems this causes:

1. **Two scoring paths.** India still needs the R server (`chart-lbw`), the
   prediction-request machinery and about 10,600 lines that Kenya no longer
   uses.
2. **Two result stores.** Observed estimates come from files for Kenya and
   from a database table for India, so the dashboard has two read paths.
3. **Jobs fail for normal reasons.** The seasonal job raises
   `no C3S systems published for 2026-12` when the forecast is a few days
   late (`seasonal_forecast.build`). That is a normal wait, not an error.
4. **Correctness depends on Dagster internals.** Climate pulls avoid running
   twice only through Dagster's `run_key`. The database claim is a plain
   SELECT (`ingestion_jobs.py`).
5. **Recent months look final.** ERA5's last two or three months can still be
   revised, but nothing says so on screen.
6. **Dead weight.** The prediction-request job and sensor polling every 5 s;
   `make climate-materialize` points at assets that don't exist.

## Target

### 1. One estimate engine

Grow `heat_outlook/dlnm.py` into `chart/estimates/`:

- **Input:** a published model release and an area's climate months, in the
  form that release needs (monthly mean Tmax today).
- **Output:** odds ratio with its 95% interval, attributable share, and the
  release and climate run used.

Kenya's observed and forecast scoring already work this way. India joins
when the modeller supplies its release in the same published format.

Every release ships its validation cases. CHART's results must match them
within 1e-3 before the release can be made active.

### 2. One result store

One `estimate` table:

| Column | |
| --- | --- |
| `place`, `outcome`, `selector` | what the estimate is for |
| `view` | observed, forecast or projection |
| `period`, `issue` | the month, and the forecast issue where there is one |
| `value`, `low`, `high` | the estimate and its interval |
| `release`, `climate_run_id` | where it came from |

Rows are written by jobs and only read by the API. This replaces
`prediction_result`, the observed-score files and the per-issue forecast
JSON, so the dashboard has one read path for every view and country.

Projections can stay as published files at first and move into the table
later.

### 3. One climate contract

One row per area, month and variable, as today, plus:

- **status:** `provisional` until ERA5's final release, then `final`;
- a monthly re-pull of months older than three months that are still
  provisional, with the estimate re-run if the value changed.

Model inputs stay ERA5 area means, because the curves were fitted on them.
A finer map layer (ERA5-Land, or 1 km anomaly on CHELSA as Expert Analytics
does) is optional and is never read by the engine. See canvas boards
36a–36g.

### 4. Dagster, pruned and steady

Keep Dagster with four jobs, each safe to run again:

| Job | Trigger | Does |
| --- | --- | --- |
| `climate_pull` | queued from Settings › Data | one country request, areas derived, then `estimates_refresh` |
| `climate_top_up` | schedule, daily | queues missing recent months and provisional re-pulls |
| `seasonal_forecast` | schedule, daily from the 10th | builds the new issue if published, else skips |
| `estimates_refresh` | after either of the above, or a new release | writes `estimate` rows for what changed |

Remove the prediction-request job and its 5 s sensor.

Rules every job follows:

- **"Nothing new yet" is a skip, not a failure.** Log the reason and exit
  cleanly.
- **Retry real outages.** A retry policy with back-off on CDS and network
  errors; bad data is never retried.
- **Claim work in the database** with `FOR UPDATE SKIP LOCKED`, and sweep
  claims stuck in `running`. Dagster's `run_key` becomes a convenience, not
  the guard.
- **Schedules where time drives the work;** sensors only for queued requests.
- **Visible failures.** Settings › Jobs shows each run's outcome and reason.
  A run-failure sensor records it.

## Phases

Each phase is its own PR to `dev` with E2E coverage (`make e2e`), and none
changes what users see until phase 3.

| # | Phase | Depends on | Removes or fixes |
| --- | --- | --- | --- |
| 0 | Safe cleanup (branch `chore/safe-cleanup`, ready) | — | about 3,400 unused lines |
| 1 | Dagster steady: skips, retries, database claims, schedules, failure records; drop the prediction-request job | — | false failures; double runs |
| 2 | `estimate` table and engine; Kenya observed and forecast write to it; dashboard reads it | 1 | two read paths for Kenya |
| 3 | India on the engine; delete the R server, prediction requests and `prediction_result` (migration) | India release from the modeller; 2 | about 10,600 lines; `chart-lbw` |
| 4 | Provisional and final climate months, monthly re-pull | 1 | recent months looking final |
| 5 | Optional finer map layer for the Kenya highlands | 4 | blurred valley and hill heat |

## E2E coverage to add

- Forecast not yet published: the job records a skip and the dashboard keeps
  the previous issue.
- CDS error: the job retries, then records a failure with its reason.
- Two pulls of the same country at once: only one claims the work.
- A run killed mid-way: the stale claim is swept and the next run finishes.
- New observed month: the `estimate` rows appear and the dashboard shows
  them for Kenya (phase 2) and India (phase 3).
- A release whose results miss its validation cases cannot be activated.
- A provisional month changes on re-pull: its estimate is re-run and the
  label turns final.

## Open decisions

1. **India's release.** Has the modeller sent India's model files in the
   same format as Kenya's? This decides phase 3.
2. **Projections:** keep them as published files, or load them into the
   `estimate` table too?
3. **Alerting:** is the Settings › Jobs record enough, or should failures
   also email the team?

## Risks

- Moving India before its release is validated would change its published
  numbers. Phase 3 waits for the validation cases to pass.
- Dropping `prediction_result` deletes India's stored history. Export it
  before the migration and compare it with the new table.
- The working tree on `feat/one-health-domain` still has about 150 files
  that are not in `dev`. They should land or be set aside before phase 2
  touches the same areas.

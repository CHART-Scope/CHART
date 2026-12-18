# Data pipeline

The user chooses a place and a simple planning option. CHART resolves the exact
three months. The data is saved before any model call.

## How the API and the worker are coupled

The API and the worker (`chart-worker`, `core/chart/jobs/`) do not call each
other directly. Postgres is their durable handoff: the API writes a request
and scores it inline when every input is already stored; otherwise the worker
claims it, pulls what is missing, scores it, and the API polls the same row
for progress and results.

```mermaid
sequenceDiagram
    actor Planner
    participant API as FastAPI
    participant DB as Postgres
    participant Worker as chart-worker
    participant ERA5 as ERA5 pipeline
    participant LBW as LBW R service

    Planner->>API: POST /climate/predict
    API->>DB: Insert or reuse prediction_request
    API-->>Planner: 202 + request_id + status_url
    Worker->>DB: Reserve queued requests (every few seconds)
    Worker->>DB: Read district_climate
    alt requested months are missing
        Worker->>ERA5: Pull the requested place's months
        ERA5->>DB: Upsert district_climate
    end
    Worker->>LBW: area + trimester + 3 monthly tmax values
    LBW-->>Worker: Conditional odds ratio
    Worker->>DB: Persist completed result
    Planner->>API: GET status_url
    API->>DB: Read request status and result
    API-->>Planner: completed result
```

The worker owns execution and logs; a request's lease, heartbeat and the
error code recorded on failure make every outcome visible from the row.
FastAPI owns request validation and HTTP responses. Postgres owns durable
state. There is no scheduler database and no queue broker.

### Country climate pulls

Settings → Data queues a separate country-wide ERA5 pull. Its saved
`climate_ingestion_job` records progress, and the worker runs one pull at a
time, oldest first. The worker is the only runner, so when it starts it
records any pull still marked running as `CLIMATE_PULL_INTERRUPTED`: that
covers crashes, redeploys and killed processes that never reached Python's
error handler, and the app offers **Retry**. A pull that fails before or
during the download is recorded failed with the error's code. An old
timestamp alone never fails a pull, because Copernicus can queue a valid
request for a long time.

ERA5 year downloads can run concurrently. Their NetCDF cache validation
serializes native file opening and closing within each worker process;
overlapping validation could otherwise reject valid files or crash in the
native library. The real cached-download CLI regression is part of `make e2e`
and verifies saved monthly outputs without contacting Copernicus.

The download cache also reuses a valid saved grid when its recorded request
covers the requested country bounds and months. `ERA5_CACHE_DIR` overrides the
local cache directory; deployed workers keep it at
`/opt/chart/data/climate/era5-cache` on the persistent climate volume. Refresh
explicitly bypasses reuse. A cache hit retains the original raw-file hash and
request provenance, and only the requested months are processed.

Observed history is loaded once per country with
`python -m chart.climate.history backfill --country IN --years N`
(`make climate-backfill`). The places are the published model configuration
(`MODEL_CACHE_DIR/outlooks/index.json`), the list the dashboard's pickers
offer, so every place at every level is filled and no territory without a
place is downloaded. Whole calendar years are requested so each request, and
its cache entry, stays the same whichever places were missing it; downloads
are padded by one grid cell and snapped to the 0.25° grid for the same reason.
An area too small to hold an ERA5 cell centre (Mombasa, Vihiga) uses the cells
it overlaps instead, and its run records that method. India's observed
estimates are then scored through the normal request path for every modelled
area and month, skipping the first three months whose model inputs precede
the history. `verify` lists any place-month still missing.

The dashboard shows both countries' observed months in one view. Kenya's
counties are scored on read by the calibrated DLNM. India's places with a live
model are read from their stored results (`chart.heat_outlook.observed_stored`)
through the same `/heat-outlook/{place}/observed` and `/observed/map`
endpoints, so opening a division, changing the month or switching outcome
never scores or downloads anything. Each month names the release that scored
it. A place without a stored month shows it as not reported. For low birth
weight every pregnancy window validated for the place and left on in Settings
is offered (Settings' default window first), because the backfill stores all
validated windows; `python -m chart.climate.history score --country IN
--years N` re-scores stored months after a model or window change.

Before asking Copernicus, the downloader looks in the local cache and then in
the mirror named by `ERA5_MIRROR_URL` (the deployment sets
`s3://chart-predictive-models/era5-cache`, read with the instance role;
unset means no mirror). Mirrored files keep their cache keys and request
sidecars, so provenance is unchanged. The server's model sync skips that
prefix.

The mirror is filled from outside the host. `GET /climate/acquisition-plan`
(public) lists, per country, the one bounding box the worker requests (the
country envelope snapped outward to the grid), the dataset and the two newest
published months, with each request's cache key. The `Acquire climate`
workflow runs `python -m era5_heat.mirror` against that plan every day at
04:00 UTC: whatever the bucket lacks is downloaded from Copernicus with the
same request and uploaded under the planned key, so the worker's next
top-up is a mirror hit. The host keeps its own Copernicus key only as a
fallback. Live check: `make e2e-infra`.

Recent months are pulled before anyone asks. Every six hours the worker
checks the two newest months ERA5 has published (it lands about six days
after a month ends). When any configured place of a country lacks one, it
queues a country pull for the missing months, runs it like an operator's pull
from Settings > Jobs, and then scores the new months. A country with a pull in flight is skipped,
and an automatic pull is not repeated within 24 hours of the last one, so a
place the grid cannot cover does not trigger a pull every evaluation. A planner therefore reads last month from the database
instead of waiting on a Copernicus download.

Heatwave days follow each country's official definition in
`core/chart/climate/heat_seasons.json`, provided by the CHART partners on
2026-10-15. India uses the IMD plains threshold, Tmax of at least 40 °C. Kenya
uses KMD's thresholds over three or more consecutive days: Nairobi 32 °C,
Mombasa 36 °C, Kisumu 37 °C, and 38 °C for Turkana, Marsabit and Mandera.
Other Kenyan counties keep CHART's 35 °C default, which is not an official
threshold. IMD's 30 °C threshold for hilly regions is recorded but not yet
applied, because no area is classified as hilly. Each run's metadata records
the threshold it used. Months pulled before this change used 35 °C everywhere,
so 12-month totals that mix old and new runs mix both definitions until those
months are pulled again.

After new district/constituency boundaries are registered, another country pull
can derive their climate inputs from those grids. Fine areas use polygon-cell
overlap weights; existing county/division methods stay unchanged. Acquisitions
include one native grid-cell margin when fine areas are present. The actual
grid footprint must cover each fine polygon completely; partial coverage is
reported as missing rather than normalized into an estimate. Daily grid maxima
are shared across areas. Derived runs are grouped by boundary version,
aggregation method and downscaling method so existing model input checks still
apply. Run identity includes the area set, geometry hashes, selected months and
raw content: new areas are processed rather than being discarded as a duplicate
download, and identical repeats do not duplicate persisted rows. This prepares
climate inputs only; it does not enable unvalidated observed health models.

## Climate and model handoff

```mermaid
flowchart LR
  choice["Place + next 3 months, hot season, or long term"] --> request["Saved plan"]
  request --> pull["Fetch missing climate months"]
  pull --> rows["Three saved monthly values"]
  rows --> check["Data check"]
  check --> model["Validated model block or blocks"]
  model --> result["Saved model result + source trace"]
```

The shared climate record requires the place, month, Celsius value, source,
issue and valid dates, quality, freshness, area calculation version, raw file,
and hash. The saved model input always has exactly three consecutive months in
newest-to-oldest order.

Mixed windows are normal: a July planning request can use a C3S forecast for
July and ERA5 history for May and June. The dashboard labels each row as a
forecast or historical input. Live runs replace sample or stale rows before the
model call, fetch only the exact required ERA5 months, and reject incomplete
calendar months.

Sources currently supported in code:

- ERA5 for past/reanalysis work and historical charts;
- official C3S seasonal monthly data for the future planning window;
- ISIMIP3b bias-adjusted projections for the MP March–May 2031–2040 scenario
  slice; the user must choose SSP1-2.6, SSP3-7.0, or SSP5-8.5;
- fixtures for tests only.

Near-term ECMWF AWS remains unavailable until its complete-month checks are
implemented. Long-term values are scenario averages, never labelled forecasts.

Run and inspect:

```bash
make migrate
make climate-api
make dev                  # the worker, logging each tick's work
make worker-run           # the worker alone; CLIMATE_USE_FIXTURE=1 for sample data
```

The dashboard shows the request ID, the worker run ID, each monthly value and
source, model release, only the place's validated model results, and any warning. A
next-hot-season plan waits in Postgres and is queued automatically when C3S can
cover the season.

## Row shape

Postgres stores one row per admin unit × month × variable × climate run. A 60-month
window with three variables (`tmax`, `tmin`, `precip`) yields 180 rows — not 60 wide
columns. See `core/README.md` for the rationale.

## The worker

`core/chart/jobs/` holds the background work as plain functions, and
`chart-worker` (`chart.jobs.worker`) runs them:

- `prediction.py` — claim a queued request, store its climate inputs, score it
- `climate_pull.py` — run one queued country pull and score the new months
- `climate_inputs.py` — decide which months of which source a place lacks and load them
- `worker.py` — the loop: predictions on a small thread pool, one pull at a
  time, the six-hourly recent-month check, the daily seasonal-forecast check,
  interrupted-pull recovery on start, a heartbeat file for the health check

`chart-worker --once` runs one tick and waits for its work; the E2E suites
use it. In production it is the `chart-worker` compose service.

## Handoff to the Python API

The climate predict API reads `district_climate` for preview and LBW
prediction. A preview still returns a manual `pull_hint`. Every new LBW
outcome request returns `202 Accepted` and persists an idempotent
`prediction_request`; it is scored inline when the required months already
exist, and otherwise the worker pulls only the requested place's missing
months before scoring.

See [Modeling](modeling.md) for the scorer's inputs, artifact provenance, and
interpretation limits.

## What the dashboard queues on its own

The spatial risk map draws every administrative area beneath the selected
geography, so on a country with many areas most of them have no result the
first time anyone looks. Rather than leaving a map of blanks, a visit queues a
small number of the missing ones.

**Three areas per visit.** The cap is deliberate and it is the whole design.
Climate is fetched per area bounding box, and a month that is not already
cached takes minutes against the Copernicus Climate Data Store. Queueing a
whole country on page load would start one download per area — 47 for Kenya —
because somebody opened a page, and would do it again for the next month they
looked at. Three per visit fills a map in over a few visits while keeping page
load cheap and predictable, and it scales to countries with far more areas
without changing behaviour.

The constant lives in one place, `AUTO_PREPARE_PER_VISIT` in
`web/src/features/dashboard/SpatialRiskMap.tsx`.

**Automatic never replaces explicit.** A *Prepare remaining N* action sits on
the map for anyone with a planning role, and queues every runnable area at
once. The automatic allowance exists so a map is not empty on arrival, not to
ration what a planner can ask for.

Three rules keep this from misbehaving:

- **Only genuinely runnable areas.** An area is queued only when it has an
  active model for the selected outcome, has no stored result, and has no run
  already in flight. Areas with no fitted model are never queued — there is
  nothing to run.
- **Never twice in a session.** Queued geography ids are remembered for the
  life of the page. Without that, a run that failed would return to "not
  calculated", be picked up on the next render, and loop.
- **Role-gated, like every other run.** The same planning roles that may
  prepare a month from the risk card may trigger this; a read-only viewer
  queues nothing, automatically or otherwise.

### What the map's four states mean

| State | Meaning |
|---|---|
| Shaded amber → red | A stored result for this area, outcome and month |
| Loading data | A run is in flight — queued, fetching observations, or scoring |
| Not calculated yet | Runnable, but nobody has asked for it |
| Not integrated | No model has been fitted for this area |

"Loading data" is read from live `prediction_request` rows rather than assumed
from what the browser just submitted, so a run started by a colleague shows as
loading here too. The last two are kept distinct because they need different
things: one is a selection away, the other needs a fitted model from the
modelling team.

Areas in every state are always drawn. An area omitted from a map reads as
though it carries no risk, which is the opposite of what an absent model means.

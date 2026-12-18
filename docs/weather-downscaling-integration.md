# Weather downscaling integration

Absorbing Expert Analytics' `chart_weather` (private repo, commit `fcdbdc5`,
2 Dec 2026, v0.2.5) into CHART's AWS deployment as drawn in Figure 3 of the
infrastructure proposal. For the call with Anna. Findings only, no code yet;
paths are in the Expert Analytics repository.

> Status, 18 December 2026: the dashboard reads the live Expert Analytics API
> for a source switch on daily temperature (see
> [observed climate](observed-climate.md#downscaled-comparison-on-the-dashboard)).
> The daily acquisition job for CHART's own ERA5 mirror runs on GitHub Actions
> (`.github/workflows/acquire-climate.yml`), the shape the downscaling job
> will follow.

## 0. Climate lab (local)

A local page reproduces canvas boards 36e to 36g with live data so the
comparison can be designed before anything ships: `/climate-lab` in the web
app and `GET /climate/lab/{place}` in core (`core/chart/climate/lab.py`).
Both are off unless enabled. To run it:

```sh
# core, from core/
CHART_CLIMATE_LAB=1 EXPERT_ANALYTICS_API_URL=<service url> \
  CLIMATE_OUTPUT_DIR=../outputs/climate \
  ../.venv/bin/python -m uvicorn chart.api.app:app --port 3210
# web, from web/
NEXT_PUBLIC_CLIMATE_LAB=1 CHART_PYTHON_API_INTERNAL_URL=http://127.0.0.1:3210 npm run dev
```

Open <http://localhost:3100/climate-lab> (localhost, not 127.0.0.1). The 100 m
side comes from the Expert Analytics export endpoint per sub-region; the
10 km side is ERA5-Land hourly through CHART's own downloader, so the first
build of a place and day waits in the Copernicus queue (about a minute) and
needs a Copernicus key (`~/.cdsapirc` or `CDSAPI_URL`/`CDSAPI_KEY`). Places:
Bhopal and Elgeyo-Marakwet; outlines in `lab_outlines.json`.

## 1. Store portability

The daily store already goes through obstore and Zarr v3; the static layers
call the Azure SDK directly.

| Module | Functions | Cloud coupling |
| --- | --- | --- |
| `services/downscaling/daily_store.py` | `write_day` (job); `read_fields`, `stored_statuses` (API) | `_zarr_store`: `AzureStore` or `LocalStore` in `zarr.storage.ObjectStore` |
| `services/downscaling/static_files.py` | `fetch_missing`, `download` (API, first use) | `ContainerClient...download_blob().readinto()` |
| `services/downscaling/azure_blob.py` | `credential`, `container_client`, `_github_oidc_token` | Managed identity or GitHub OIDC to Entra |
| `core/config.py` | `azure_storage_account`, `climate_store_container`, `climate_static_container` | Account set means Blob |
| `regions.py`, `scripts/fetch_static_layers.py` | GeoJSON in the image; layers written to disk | None; upload is by hand |

Minimal diff shape: two URL settings (`CLIMATE_STORE_URL`,
`CLIMATE_STATIC_URL`, empty meaning local) replace the three Azure ones;
`_zarr_store` becomes `obstore.store.from_url(...)`, giving `S3Store` on the
default AWS credential chain; `fetch_missing`/`download` move to
`obstore.get` streamed into the existing `.partial` file; the Azure packages
become an optional extra. About 60 lines plus three test modules. PR #187
edits `daily_store.py`, so land it first.

## 2. Arbitrary polygons

```python
def compute_on_request(
    variable: Variable,
    daily_fields: Mapping[DownscaledVariable, xr.DataArray],
    inputs: Mapping[DownscaledVariable, VariableInputs],
    assets: RegionAssets,
    target_grid: TargetGrid,
    window: Window,
) -> Iterator[Block]:
```

It takes a pixel window on a region's target grid, not a polygon, and knows
nothing about configured regions. One layer up, `serving.compute`,
`serving.area_window(grid, geometry)` and `serving.AreaStats(geometry, grid,
window)` accept any Shapely geometry. Only the HTTP layer restricts the
area: `api/routes/climate.py::_area` resolves `region_id`/`region_name`
through `regions.region_geometry` from `data/regions/*.geojson`.

So the place import is small: load CHART's polygons and call `serving`
directly, keyed by the region file each falls in. Cheapest shape: one
whole-grid compute per region, day and variable, every polygon
zonal-statted from the same blocks. Issue #156's figure (a constituency over
5 years in 8.3 s) implies seconds per Kenya day and variable, and tens of
CPU-hours for a backfill to 1981. Provenance difference to record: the Expert
Analytics statistic is the mean of 100 m pixels with centres inside the polygon;
CHART's ERA5 means use cell-centre or overlap weights
(`climate/country_pull.py`).

## 3. Runtime footprint

- Python 3.14 (`requires-python >= 3.14`), `python:3.14-slim`, uv.
- Heavy dependencies: rasterio, rioxarray, xarray, geopandas, scipy,
  rasterstats, zarr 3, obstore, h5py, cdsapi, whitebox, plotly, two Azure
  packages. Whitebox and plotly serve only the scripts.
- Image built here for linux/amd64: 782 MB, 633 MB of it the virtualenv.
- Memory (issue #175, 2 CPUs): point and one-day region requests are small,
  0.03 to 1.3 s; a 31-day region series peaks at 1.17 GB; the largest export
  1.58 GB; three at once 3.1 GB. The Expert Analytics test container is 1.5 vCPU / 3 GiB,
  `climate_bulk_slots = 1`. `serving._INPUTS` keeps CHELSA resident (110 MB
  per variable for Kenya): about 1 GB steady RSS when warm.
- Sizing: 1 vCPU, 2 GiB reservation, 3 GiB limit, bulk slots at 1. The
  static assets directory needs a named volume, or every restart
  re-downloads 1 to 2 GB per region through `fetch_missing`.

## 4. The daily job on GitHub Actions against S3

`downscale-daily.yml` today: cron 04:00 UTC, `workflow_dispatch` with a
date, a concurrency group, `environment: azure-dev`, `id-token: write`,
`~/.cdsapirc` from the `CDS_API_KEY` secret, then
`scripts/update_daily_store.py` with three `AZURE_*` variables.

Changes: swap the environment and Azure variables for
`aws-actions/configure-aws-credentials` (role trusted to CHART-Scope/CHART,
eu-north-1) plus `CLIMATE_STORE_URL` on the `downscale/` prefix, with an IAM
policy limited to that prefix. The checkout step is the real decision: a
vendored copy, a fork under CHART-Scope, or the Expert Analytics repository with a deploy key.

Run time: the last 23 scheduled runs took 4 to 8 minutes, one 13; a
`--date` rerun about 3. `_github_oidc_token` re-exchanges because a run can
wait hours on CDS; AWS sessions last 1 hour by default, so a backfill run
(PR #185, `load_daily_store.py`, unmerged) needs `role-duration-seconds` or
chunked dispatches.

CDS key: a personal token of one CDS account that accepted the ERA5-Land
licence, today an Expert Analytics person's. CHART needs its own (core
already reads `~/.cdsapirc` for the ERA5 top-up); one account is one CDS
queue shared by both jobs, so keep requests sequential.

## 5. Hand-over list

Sizes are estimates from the grids (Kenya 8,901 x 11,292 pixels at 100 m,
MP 8,932 x 6,456); ask for real totals.

| Key | Needed by | Approx size |
| --- | --- | --- |
| `climate-store/{region}/era5_land_daily.zarr`, 2 regions | API, daily job | Tens of MB today; about 3 GB backfilled to 1981 (#156) |
| `climate-static/{region}/target_grid_100m.json`, `elevation_100m.tif` | API | 0.2 to 0.4 GB per region |
| `chelsa_{v}.tif` x4, `stage1_elevation_{v}.tif` x5 | API | 0.5 GB Kenya, 0.3 GB MP |
| `era5_climatology_{v}.nc` x4 (max pending), `lapse_rate_{v}.json`, `precip_elevation_slope_total_precipitation.{tif,json}` | API | Under 0.5 GB |
| `dem.tif`, `slope.tif`, `aspect.tif`, `tri.tif`, `worldcover.tif` | Setup, calibration | 5 to 15 GB per region |
| `ghcn_stations*.csv`, `ghcnd-stations.csv` | Validation | Under 100 MB |

The raw shapefiles are gitignored; provenance is a TODO in
`data/regions/README.md`.

## 6. Data readiness for CHART's models

`/api/v1/climate/dates` on 16 Dec 2026: `temperature_2m`,
`temperature_2m_min`, `total_precipitation` and `relative_humidity_2m` cover
2026-11-05 to 2026-12-10, all provisional. `temperature_2m_max` has no
periods: its 1981 to 2010 baseline is unbuilt (#141: min done, max "around
Christmas"; fetch script PR #127 unmerged). CHART's daily model input is
`tmax_c`, so Tmax is the variable that matters. Backfill (#160) and its
loader (#185) are open.

Day boundary: the UTC day, 24 hourly steps (`sources/era5_land.py::
fetch_era5_land_day`). `delta_method.reduce_to_daily` takes the mean for
temperature and dewpoint, hourly min and max for the extremes, and the 23:00
accumulation for precipitation (slightly low, consistently). A UTC day runs
03:00 to 03:00 in Kenya and 05:30 to 05:30 in MP.

Provisional to final: `expver == "0001"` is final, else provisional, kept
per day in the store's state bits. `update_daily_store.py` refetches
provisional days once 60 days old, 5 per run, oldest first, stopping at the
first still provisional. Values change then, so CHART's import must upsert
and carry the status (`district_climate_day.quality_status` exists).
`/dates` intersects both regions: a failed day in one hides both.

## 7. Licence and attribution

- Expert Analytics code: no `LICENSE` file, `license: null` on GitHub. CHART is
  AGPL-3.0-only, so the grant must be compatible (MIT, Apache-2.0 or AGPL)
  with an Expert Analytics AS copyright line.
- ERA5-Land: Licence to Use Copernicus Products. "Generated using Copernicus
  Climate Change Service information (2026)"; cite DOI 10.24381/cds.e2161bac.
  Derived data may be redistributed.
- CHELSA V2.1: CC0 on the dataset page (some sources say CC BY 4.0; verify).
  Cite Karger et al. (2017), Sci. Data 4:170122.
- ESA WorldCover 2021 v200: CC BY 4.0. "© ESA WorldCover project 2021 /
  Contains modified Copernicus Sentinel data (2021) processed by ESA
  WorldCover consortium".
- Copernicus DEM GLO-30: "produced using Copernicus WorldDEM-30 © DLR e.V.
  2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under
  COPERNICUS by the European Union and ESA; all rights reserved".
- GHCN-Daily: NOAA, public domain; cite Menne et al. (2012). Calibration
  only, as are WorldCover and the DEM.

AWS Open Data listing: feasible (a derived Copernicus product of about
3 GB, static layers from open sources) and in line with CHART's
digital-public-good intent. Since every CHART bucket is closed, it would be
a separate public bucket filled by copy, under CC BY 4.0 with a citation
agreed with Expert Analytics. After the backfill and Tmax baseline exist.

## Questions for the call

Ordered by how much the answer changes the design.

1. Where does the code live after hand-over: vendored into CHART, a fork
   under CHART-Scope, or your repo checked out by our workflow? Under which
   licence and copyright line?
2. Is the place import acceptable as a direct call into `serving` with our
   polygons, bypassing the HTTP caps? Any pitfalls with county-sized windows
   (6 to 8 Mpx) beyond `_BLOCK_PIXEL_DAYS`?
3. Tmax baseline (#141): when does `era5_climatology_temperature_2m_max.nc`
   land for both regions, and who finishes it after the Azure turn-down?
4. Backfill (#160, #185): run to 1981 on Azure before the move, or from
   CHART's GitHub into S3? Expected CDS time per month?
5. Would you make the S3 change in your repo (section 1) or should we? Does
   PR #187 merge first?
6. Container totals from `az storage blob list` for `climate-store` and
   `climate-static`; should the DEM, terrain and WorldCover layers be copied?
7. CDS: is `CDS_API_KEY` a personal token? Can CHART register its own
   account and run both CDS jobs on it sequentially?
8. Provisional to final: should CHART re-import a day when it turns final,
   or freeze what the models were scored on?
9. Day boundary: is a UTC day acceptable for Tmax in Kenya and MP, or should
   the import shift to local days at the hourly level?
10. Method versioning: how will a Stage 2 or baseline change be versioned so
    CHART's `source_version` stays honest (today only `version` 0.2.5)?
11. Shapefile provenance and licence for the Kenya and MP boundaries
    (`data/regions/README.md` TODO).
12. Public listing of the daily store under CC BY 4.0 with joint attribution:
    yes, no, later?

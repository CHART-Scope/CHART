# CHART

CHART is the Climate x Health Adaptation and Resilience Tool, a climate-health
planning platform.

Documentation: [https://chart-scope.github.io/CHART/docs/](https://chart-scope.github.io/CHART/docs/)

CHART is developed as open-source infrastructure for public-interest climate
and health planning. Its project-authored software and documentation are
licensed under the [GNU Affero General Public License v3.0](LICENSE). See
[NOTICE](NOTICE) for copyright, dependency, and imported-content boundaries.
The project is designed to support digital-public-good principles; this is a
statement of intent, not a claim of certification by the Digital Public Goods
Alliance.

## What runs

- `web`: the canonical Next planning interface and design system.
- `core`: the single FastAPI application API and analytical engine.
- `core/chart/jobs`: the background worker that fetches climate data before running a model.
- `pipelines`: climate adapters, boundaries, and versioned model runtimes.
- `infra`: local and EC2 deployment.

The old Fastify service is no longer installed, started, deployed, or allowed to
migrate the CHART database. Python and Alembic now own the application API and
database.

## Run locally

```bash
make install
make run
```

`core/` was named `backend/` until September 2026. If you have an existing
checkout, run `make install` after pulling: editable installs pin an absolute
path, so `import chart` keeps resolving to the old directory until they are
rebuilt.

Open:

- Explore (public map, no sign-in): `http://127.0.0.1:3100/explore`
- Planning app: `http://127.0.0.1:3100/plan`
- Risk dashboard: `http://127.0.0.1:3100/dashboard/<place>`
- Design system: `http://127.0.0.1:3100/design-system`
- Python API docs: `http://127.0.0.1:3210/docs`
- R prediction model health: `http://127.0.0.1:8000/health`
- Keycloak: `http://127.0.0.1:8080`

The planning page lets an authorised user plan the next three months, save the
next hot season, or explore long-term heat. It shows the real climate values
and sources plus only the model results validated for the selected place.
Model releases currently cover India and Kenya, for low birth weight and for
under-five mortality. A state- or county-wide release shows one population
association without claiming a pregnancy-stage result. Saved plans and results
survive reloads.

The dashboard reads those saved results back for a place. `/design-system`
renders the live token and component gallery.

## Useful commands

```bash
make migrate
make climate-api
make worker-run
make lbw-run
make web
make verify
```

`make web` runs `next dev` with Turbopack (each route compiles in under a
second, with less memory than webpack); production builds and the E2E suite
still use `next build --webpack`.

Adding a place or model: [docs/add-geography-and-model.md](docs/add-geography-and-model.md).

Load observed climate history once per country after setup (see
[Getting started](docs/getting-started.md#load-climate-history)):

```bash
make climate-backfill COUNTRY=IN YEARS=2
```

The dashboard reads stored data only; the worker's six-hourly check keeps the
newest months current. What the dashboard shows: [docs/dashboard.md](docs/dashboard.md).

## Telemetry

A deployed CHART reports once a day that it is running: a random id, its
version and its database revision. It never sends people, places or health
data. To turn it off, put `CHART_TELEMETRY_URL=` (empty) in `.env.prod`. A
local `make run` reports nothing. Details:
[docs/telemetry.md](docs/telemetry.md).

## Digital public good and licence

CHART is designed to be inspected, adapted, self-hosted, and improved by
public institutions and their partners. Hosted modifications remain subject
to the AGPL network-source requirements.

The repository may also reference imported action records, media, restricted
health data, or model artefacts with separate rights and distribution rules.
The project licence does not override those restrictions.

Read the [digital public good and licensing guide](docs/licensing.md) before
redistributing CHART or operating a modified public service. This
digital-public-good statement describes the project's intent and does not
claim current certification by the Digital Public Goods Alliance.

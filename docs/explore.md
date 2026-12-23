# Explore: CHART without an account

`/explore` is the public, map-first view of CHART. A visitor picks India or
Kenya and a health outcome, clicks any place on the map, and reads its
estimate: the share of low birth weight or under-five deaths linked to heat.
A double click, or "Open its …", moves down a level (state → divisions →
districts; country → counties → constituencies). The URL holds every choice,
so a view can be shared as a link.

## Layout

Explore follows frames 02a–02c of the "CHART user flow" design canvas. It
opens under the public site's header ("Climate x health modeling" current)
and a toolbar with the breadcrumb (CHART toolkit › Climate x health risks),
the place search and the country choice. The panel reads top to bottom, and
nothing repeats:

1. **Place**, then the **use case** as the dashboard's labelled pill
   dropdowns (design 02a): climate hazard (extreme heat), health domain
   (maternal, newborn and child health) and the health outcome.
2. **Climate attributable health risk**: the question the estimate answers,
   "What share of low birth weight cases in Kenya may be attributable to heat
   exposure?", following the outcome and place.
3. **Time, as three tabs** (the dashboard's shared outlook tabs): **Observed** (a past month, from Copernicus ERA5
   reanalysis), **Forecasted** (the Copernicus C3S seasonal forecast) and
   **Projected** (a future period under an emissions scenario, from ISIMIP
   climate models).
4. **The estimate**, always there and following the tab: the share, when it
   is for, its ratio with the 95% interval, its range, and the dashboard's
   precision badge.
5. **That tab's controls only**: the dashboard's month picker (year dropdown
   over the month grid) for Observed (with the
   official heat season and its source, and where the temperatures come from:
   Copernicus ERA5 reanalysis and the day it was last refreshed); the six
   months and their line for Forecasted; period length, period and emissions for Projected.
6. **Seasonal cycle**, always, as context: the year against the average year
   (Observed), the average year (Forecasted), the period against 1981–2010
   (Projected); then **How it changes** across periods (Projected only).

The map shows the heat share only. The dashboard's context layers
(temperature, heatwave days, population density), population counts (panel
and hover card) and the planning link are not part of the public view. Its
classes are the dashboard's up to 20% (cream, gold, orange, magenta), then
four deeper magenta steps to >35% so high projected shares stay apart. Links from before (`layer=…`, `map=…`) open the
heat share for the same place, time and month.

## Historical and projected

Some releases are fitted only for the areas inside a place: Madhya Pradesh's
under-five mortality release has a fit for each division and none for the
state (`coverage_gaps` in its release file). Such a place says "Estimated for
each division, not Madhya Pradesh as a whole. Choose one on the map." on
Observed and Forecasted, and the dashboard's observed capability gives the
same reason, instead of "no estimate". A state figure needs a state fit from
the modeller; CHART does not add up the divisions.

On Observed the seasonal cycle is the selected year's observed months against
the average year, with the year's average share; months with no heat excess
count as 0%. On Projected it is the period's typical year against
1981–2010.

## Outside the covered places

A click on the map where no area is drawn is checked against each country's
outline (its population map, already cached by Explore): inside a covered
place, Explore moves there; anywhere else a card says CHART is not there yet
and links to `/support?near=<lat>,<lng>`. That public page says what is
covered (Kenya; Madhya Pradesh, India), the three ways to help (health data,
climate and modelling work, partnership or funding) and opens an email to
info@scopeimpact.fi with the area filled in. The landing page links to it too.

## Precision

Under a place's estimate, the dashboard's precision badge (High, Moderate,
Low) says how firm it is; it opens the same "what the levels mean" box as the
dashboard. These are the dashboard's classes, computed by the API from the
95% interval of the odds or risk ratio (`core/chart/risk/precision.py`,
thresholds agreed with the health team), and the ratio and its interval are
shown beside it. They follow the estimate as the tab, month, period or
scenario changes. A forecast month carries the model's own interval at the
central forecast (saved with each issue), so it shows its precision like an
observed month; its "Range" line is a different uncertainty, the spread
across forecast systems. A place shown as the mean of its places (Kenya as a
whole) has no single interval and shows no badge. A low-precision figure is
drawn a little softer. The map's colours do not carry precision.

## Next six months

The **Forecast heat share** layer and each place's **Forecasted** panel come
from the Copernicus C3S multi-system seasonal forecast (nine centres: ECMWF,
Météo-France, DWD, CMCC, NCEP, UK Met Office, JMA, ECCC, BOM), the best
available source for the coming months: 1° grid, issued on the 10th of each
month, six months ahead. Raw forecast temperatures carry each system's bias,
so CHART uses C3S's maximum-temperature **anomalies** (each system against its
1993–2016 hindcast normal) and adds them to the place's own ERA5 normal for the
calendar month (2006–2016), so forecasts sit on the scale the models read.
The central value is the mean of systems; the range is the coolest and
warmest system. A month the model scores below a risk ratio of 1 is shown as
0% (no heat excess) in both countries, never as missing. A place with no
model of its own (Kenya as a whole, a state without an under-five curve)
shows the mean of the places directly beneath it, as the observed view
averages Kenya's counties. Each place's months are scored with its own models: Kenya's
calibrated national curves (counties and constituencies; under-five by
shifting each 2006–2016 year's daily series by the forecast's departure from
normal), India's live models (districts with their division's; under-five
with the forecast repeated over its lags, the release's interactive
profile). `python -m chart.climate.seasonal_forecast build --country KE`
builds an issue and saves it to `MODEL_CACHE_DIR/forecasts/{country}-{issue}.json`
(downloads are kept under `ERA5_CACHE_DIR/c3s-seasonal`, so a rebuild does not
queue at the CDS again); the worker checks daily and
rebuilds both countries when C3S publishes a new issue. Beyond six months
forecast skill is too low to show; the projections start in the next
five-year period.

The **Forecasted** tab puts the six months right under the estimate: a
row of months (a firmer divider where the year turns, heat-season months
underlined in amber), then the place's line, in the seasonal cycle's style,
with the central forecast, the range across systems shaded behind it and the
heat season marked. Either picks the map's month, and the estimate follows.

## Population

Public Explore shows no population. `GET /heat-outlook/{place}/population`
(WorldPop Global2 R2025A, see `core/scripts/worldpop_population.py`) still
serves the dashboard, and Explore reads a country's population map only for
its outline, when a click lands outside the drawn areas.

## Finding a place

The search box autocompletes any state, division, district, county or
constituency in either country (names that start with the text first, larger
areas first); an empty box lists the areas being viewed. Picking a place
moves the view to its country, outlines it on the map, dims the rest and
zooms to it. Hovering an area shows its value, its rank among the areas
shown, and fetches its details so the click is instant.

Emissions scenarios read as **Low / Medium / High** (with the SSP code
beneath), ranked by the scenarios a release publishes: SSP1-2.6, SSP3-7.0 and
SSP5-8.5 for the current handover. The seasonal cycle is a line of the
typical share in each month for the chosen period, against the 1981–2010
baseline, with the official heat season shaded.

Explore does not request actions or vulnerability assessments, including
when a visitor opens an older link containing `vra=1` or
`layer=vulnerability`. **Log in** in the header signs in.

Drilling back is as direct as drilling in: the **↑** button on the map first
leaves the selected place (zooming back out to the whole area), then goes up a
level with the place you came from outlined; the breadcrumb jumps to any
ancestor; and the browser's Back and Forward step through the places visited.
Outcome, time, month, period and emissions are kept throughout.

## Caching

Three layers keep a view from loading twice. The API builds each published
read once per **data version** (`core/chart/api/read_cache.py`: the newest
climate run, stored prediction, active model, forecast and
population files, and the deployed image) and keeps it. The version is re-read
every five minutes, so new results appear within five minutes even while a
load writes rows. It sends an `ETag`
and `Cache-Control` (public for visitors, private for signed-in users, one
minute, then revalidate), so a browser reload either reuses its copy or gets
a 304 without the server rebuilding anything. Explore's own page cache
answers any read already made this visit, including hover prefetches.
Responses are keyed by the caller's Authorization header; the cache is on
where `CHART_READ_CACHE=1` (the deployed API).

A frame's outlines are fetched once. The first map of a frame brings its
boundaries; every later one (another time, month, layer or population) is requested with `geometry=false` and carries only the values,
which are laid on the kept outlines (`web/src/lib/mapOutlines.ts`, shared with
the dashboard).

## Loading

Each read is made once per page and only once every choice it depends on is
known, so a view loads in one step. The observed map is the exception that
makes the first view fast: with no month in the link it asks for the
newest month (the API's default) at once, beside the panel's reads, rather
than waiting to learn which month that is; a linked month is asked for
directly. Choosing the newest month later answers from the same read.
Shown values stay until their replacement arrives, so the map recolours in place instead of blanking. Kenya's
county estimates, which are scored from stored ERA5 rather than read from
stored results, are cached on the server per county until a new ERA5 run is
stored, and warmed in the background when the API starts (twenty years of
daily under-five scoring otherwise took longer than the proxy allows).

## Public read

Explore only reads stored, published estimates; nothing is downloaded or
scored when a visitor opens a place (see [Observed climate data](observed-climate.md)).
The API serves those reads without a sign-in when `CHART_PUBLIC_READ=true`:

| Open to visitors                                                                               | Still requires sign-in                                             |
| ---------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| `GET /heat-outlook/{place}`, `/map`, `/observed`, `/observed/map`, `/climate`, `/capabilities` | Predictions and climate pulls (`POST /climate/...`)                |
| Published heat seasons | All VRA routes, model settings, users, workspaces and audit |
| `GET /geographies` (already public)                                                            | Saved plans and the planning dashboard                             |

A visitor reads as the `public_viewer` role over every published place. The
variable defaults to `false`: an installation holding data it may not publish
leaves it off, and every read then needs a signed-in user as before.

## Map

The map is MapLibre GL over OpenFreeMap's Positron basemap (open data from
OpenStreetMap, no API key; `NEXT_PUBLIC_EXPLORE_BASEMAP` overrides the style
URL). Areas are CHART's own simplified boundaries. Heat shares use 5-point classes
up to 35%: projected shares in Madhya Pradesh run 25–34% across divisions, and
the dashboard's top class ("over 15%") painted the whole state one colour. If the basemap cannot load, the areas are drawn on a plain
background, so the map never comes up empty.

## Phones and tablets

Up to 860 px wide (phones, portrait tablets) Explore is one page that scrolls:
the map on top at 58% of the screen height (at least 300 px), the panel full
width beneath, its sections at most 680 px wide on tablets. The legend keeps to
one line of band starts (0, 5, 10 … >35%). Wider screens, landscape tablets
included, keep the panel beside the map. `web/e2e/explore-responsive.spec.ts`
checks iPhone SE, iPhone 14, Pixel 7, iPad mini, iPad Air and iPad landscape:
no sideways scroll, map and legend sizes, the panel's place, the forecast row,
search and reaching the end of the panel.

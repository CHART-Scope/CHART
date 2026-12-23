import { expect, test, type Page } from "@playwright/test";

import { json } from "./support/fakeApi";
import {
  fixtures,
  installKenya,
  observedFixtures,
  type KenyaOptions,
} from "./support/kenya";

// The public Explore view: no sign-in, every request anonymous, the map
// shaded from published estimates, and a place's estimate, seasonal cycle
// and projected change in the side panel. Responses are the real Python
// service's Kenya output (support/kenya.ts). The basemap host is blocked so
// the map must still draw its areas on the plain fallback style.

async function openExplore(page: Page, query: string, options: KenyaOptions = {}) {
  const authorized: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/api/chart/") && request.headers()["authorization"])
      authorized.push(request.url());
  });
  await page.route("https://tiles.openfreemap.org/**", (route) => route.abort());
  const api = await installKenya(page, true, ["/kenya"], options);
  await page.goto(`/explore?${query}`);
  return { api, authorized };
}

test("a visitor explores Kenya's observed months without signing in", async ({
  page,
}) => {
  const { api, authorized } = await openExplore(page, "frame=geo-ke&outcome=lbw");

  await expect(page).toHaveURL(/\/explore\?/);
  await expect(page.getByRole("heading", { level: 1, name: "Kenya" })).toBeVisible();
  const estimate = page.getByTestId("explore-estimate");
  await expect(estimate).toContainText("Aug 2026");
  await expect(estimate).toContainText("14.7%");
  await expect(page.getByTestId("explore-ratio")).toHaveText(
    "Odds ratio 1.19 (95% CI 1.02–1.35)",
  );
  // Three times, as tabs; Observed is the one open.
  const tabs = page.getByRole("tablist", { name: "Time" }).getByRole("tab");
  await expect(tabs).toHaveText(["Observed", "Forecasted", "Projected"]);
  await expect(tabs.first()).toHaveAttribute("aria-selected", "true");
  // The dashboard's outlook tabs: the shared Tabs, nexus blue underline.
  await expect(tabs.first()).toHaveCSS("color", "rgb(56, 62, 233)");
  await expect(tabs.first()).toHaveCSS("border-bottom-width", "3px");
  // How firm it is: the dashboard's precision badge, no signal bars, which
  // opens what the levels mean.
  const precision = estimate.getByRole("button", { name: /precision means/ });
  await expect(precision).toHaveAccessibleName("What high precision means");
  await expect(precision).toContainText("High");
  await expect(estimate.getByRole("img", { name: /precision/ })).toHaveCount(0);
  await precision.click();
  const precisionInfo = page.getByRole("dialog");
  await expect(precisionInfo).toContainText(/precision/i);
  await page.keyboard.press("Escape");
  await expect(precisionInfo).toHaveCount(0);
  await expect(
    page.getByText(
      /Hot season: Dec–Mar, peak in Feb \(Kenya Meteorological Department\)/,
    ),
  ).toBeVisible();
  // The season names its source, and links to it.
  await expect(
    page.getByRole("link", { name: "Kenya Meteorological Department" }),
  ).toHaveAttribute("href", /^https:\/\//);
  await expect(page.getByTestId("explore-legend")).toContainText("Observed heat share");
  // Up to 15–20% the classes are the dashboard's colours, so a place reads
  // the same on both; the deeper steps above carry on from its magenta.
  const swatches = page.getByTestId("explore-legend").locator("i");
  await expect(swatches).toHaveCount(8);
  for (const [index, colour] of [
    "rgb(242, 237, 207)",
    "rgb(217, 164, 65)",
    "rgb(196, 99, 42)",
    "rgb(163, 21, 79)",
  ].entries()) {
    await expect(swatches.nth(index)).toHaveCSS("background-color", colour);
  }
  await expect(page.getByTestId("explore-map").locator("canvas")).toBeVisible();
  // The map loads once, for the newest month, without waiting for the
  // panel's reads to learn which month that is.
  const mapReads = () =>
    api.requests.filter((item) => item.includes("/heat-outlook/geo-ke/observed/map"));
  await expect.poll(() => mapReads().length).toBe(1);
  expect(mapReads()[0]).not.toContain("month=");
  // Explore stands on its own: no Learning Hub detour.
  await expect(
    page.getByRole("link", { name: /Learning hub|How CHART works/i }),
  ).toHaveCount(0);

  // Months held for the year are offered; choosing one moves the estimate.
  // The dashboard's month picker: a year above, the year's months below.
  const months = page.getByRole("group", { name: "Months in 2026" });
  await months.getByRole("button", { name: "Jun" }).click();
  await expect(estimate).toContainText("Jun 2026");
  // The figure at the top follows, its precision with it.
  await expect(page.getByTestId("explore-ratio")).toContainText("95% CI 1.03–1.33");
  await expect(precision).toHaveAccessibleName("What high precision means");
  await expect(page).toHaveURL(/month=2026-06/);
  await expect.poll(() => mapReads().length).toBe(2);
  // Going back to a month already seen answers from memory, no reload.
  await months.getByRole("button", { name: "Aug" }).click();
  await expect(estimate).toContainText("Aug 2026");
  expect(mapReads()).toHaveLength(2);

  expect(authorized).toEqual([]);
  await page.screenshot({
    path: "../outputs/e2e/web/explore-observed.png",
    fullPage: true,
  });
});

test("observed months say where their temperatures come from and when they were refreshed", async ({
  page,
}) => {
  await openExplore(page, "frame=geo-ke&outcome=lbw");

  const source = page.getByTestId("explore-data-source");
  await expect(source).toHaveText(
    "Temperatures: Copernicus ERA5 reanalysis, refreshed 12 Sep 2026.",
  );
  await expect(
    source.getByRole("link", { name: "Copernicus ERA5 reanalysis" }),
  ).toHaveAttribute(
    "href",
    "https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels",
  );
  await expect(source).toHaveCSS("font-size", "12px");
  await page.screenshot({
    path: "../outputs/e2e/web/explore-data-source.png",
    fullPage: true,
  });
  // It describes the observed input only.
  await page.getByRole("tab", { name: "Projected" }).click();
  await expect(page.getByRole("group", { name: "Period", exact: true })).toBeVisible();
  await expect(source).toHaveCount(0);
});

test("observed months without a recorded refresh date show no date", async ({
  page,
}) => {
  await openExplore(page, "frame=geo-ke&outcome=lbw", { refreshedOn: null });

  await expect(page.getByTestId("explore-estimate")).toContainText("Aug 2026");
  await expect(page.getByRole("group", { name: "Months in 2026" })).toBeVisible();
  await expect(page.getByTestId("explore-data-source")).toHaveCount(0);
});

test("selecting a county shows its seasonal cycle and projected change", async ({
  page,
}) => {
  const { authorized } = await openExplore(page, "frame=geo-ke&outcome=lbw");

  // The search autocompletes as you type and Enter takes you there.
  const search = page.getByRole("combobox", { name: "Search places" });
  await search.fill("Kaji");
  await expect(page.getByRole("option").first()).toContainText("Kajiado");
  await expect(page.getByRole("option").first()).toContainText("County · Kenya");
  await search.press("Enter");
  await expect(page.getByRole("heading", { level: 1, name: "Kajiado" })).toBeVisible();
  await expect(page).toHaveURL(/frame=geo-ke&place=geo-ke-kajiado/);

  // On the historical layer the cycle is the selected year's observed
  // months against the average year: May-Sep 2026 average 19.1%.
  const cycle = page.getByTestId("explore-seasonal-cycle");
  await expect(cycle).toContainText("Seasonal cycle, 2026");
  await expect(cycle.locator("svg title")).toHaveCount(12);
  await expect(cycle.locator("[data-season-month]")).toHaveCount(4);
  await expect(cycle.locator("path")).toHaveCount(2);
  await expect(page.getByTestId("explore-year-average")).toContainText(
    "Year average: 19.1%",
  );
  // Past months show no projection controls or periods.
  await expect(page.getByTestId("explore-projection")).toHaveCount(0);
  await expect(page.getByRole("group", { name: "Period", exact: true })).toHaveCount(0);

  await page.getByRole("tab", { name: "Projected" }).click();
  await expect(page.getByRole("group", { name: "Period", exact: true })).toBeVisible();
  // Past months and their pickers give way.
  await expect(page.getByRole("group", { name: /^Months in / })).toHaveCount(0);
  // The figure at the top is now the period's, with its precision.
  await expect(page.getByTestId("explore-estimate")).toContainText("2041–2060");
  await expect(
    page
      .getByTestId("explore-estimate")
      .getByRole("button", { name: /precision means/ }),
  ).toHaveCount(1);
  const projection = page.getByTestId("explore-projection");
  // The baseline and the non-overlapping 20-year periods, not every window.
  await expect(projection.getByRole("listitem")).toHaveCount(5);
  // Projections show the period's typical year instead, season shaded.
  await expect(cycle).not.toContainText("observed");
  await expect(cycle.locator("path")).toHaveCount(1);
  await expect(cycle).toContainText("Heat season");
  await page
    .getByRole("group", { name: "Period", exact: true })
    .getByRole("button", { name: "2061–2080" })
    .click();
  await expect(page).toHaveURL(/period=2061-2080/);
  await expect(page.getByTestId("explore-legend")).toContainText("2061–2080");
  // Emissions read as Low / Medium / High, each with its SSP code.
  const scenarios = page.getByRole("group", { name: "Scenario" }).getByRole("button");
  await expect(scenarios).toHaveText(["LowSSP1-2.6", "MediumSSP3-7.0", "HighSSP5-8.5"]);
  await expect(page.getByTestId("explore-legend")).toContainText(
    "High emissions (SSP5-8.5)",
  );
  await scenarios.filter({ hasText: "Low" }).click();
  await expect(page).toHaveURL(/scenario=ssp126/);
  await expect(page.getByTestId("explore-projection")).toContainText(
    "low emissions (SSP1-2.6)",
  );
  // High projected shares keep their own classes instead of one ">15%".
  await expect(page.getByTestId("explore-legend")).toContainText("30–35%");
  await expect(page.getByTestId("explore-legend")).toContainText(">35%");
  // Shorter periods are a choice, still without overlapping windows.
  await page
    .getByRole("group", { name: "Period length" })
    .getByRole("button", { name: "10 years" })
    .click();
  await expect(
    page.getByRole("group", { name: "Period", exact: true }).getByRole("button"),
  ).toHaveText(["1981–2010", "2011–2020"]);

  expect(authorized).toEqual([]);
  // Drilling back up keeps every setting, and moves the map out.
  const before = new URL(page.url()).searchParams;
  await page.getByRole("button", { name: "↑ All of Kenya" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Kenya" })).toBeVisible();
  await expect(page).not.toHaveURL(/place=/);
  const after = new URL(page.url()).searchParams;
  for (const key of ["outcome", "view", "period", "scenario", "length"])
    expect(after.get(key)).toBe(before.get(key));
  // A country has nothing above it.
  await expect(page.getByRole("button", { name: /^↑/ })).toHaveCount(0);
  // The browser's Back returns to the county; Forward goes up again.
  await page.goBack();
  await expect(page.getByRole("heading", { level: 1, name: "Kajiado" })).toBeVisible();
  await expect(page).toHaveURL(/place=geo-ke-kajiado/);
  await expect(page.getByRole("tab", { name: "Projected" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.goForward();
  await expect(page.getByRole("heading", { level: 1, name: "Kenya" })).toBeVisible();

  await page.screenshot({
    path: "../outputs/e2e/web/explore-projection.png",
    fullPage: true,
  });
});

test("public Explore follows the design: heat share only, in the site's frame", async ({
  page,
}) => {
  const { api } = await openExplore(page, "frame=geo-ke&outcome=lbw");

  // Frame 02a: the public header with Explore current, then the breadcrumb.
  const nav = page.getByRole("navigation", { name: "Main navigation" });
  await expect(
    nav.getByRole("link", { name: "Climate x health modeling" }),
  ).toHaveAttribute("aria-current", "page");
  await expect(page.locator("header").first()).toHaveCSS(
    "background-color",
    "rgb(43, 45, 49)",
  );
  await expect(page.getByRole("navigation", { name: "Breadcrumb" })).toHaveText(
    /CHART toolkit.*Climate x health risks/,
  );
  // The use case, then the question the estimate answers.
  await expect(page.getByText("Extreme heat", { exact: true })).toBeVisible();
  await expect(page.getByText("Maternal, newborn and child health")).toBeVisible();
  await expect(page.getByTestId("explore-question")).toHaveText(
    "What share of low birth weight cases in Kenya may be attributable to heat exposure?",
  );
  // The use case is the dashboard's labelled pill dropdowns (02a).
  const outcome = page.getByRole("combobox", { name: "Health outcome" });
  await expect(page.getByRole("combobox", { name: "Climate hazard" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Health domain" })).toBeVisible();
  await outcome.click();
  await page.getByRole("option", { name: "Under-five deaths" }).click();
  await expect(page.getByTestId("explore-question")).toContainText("under-five deaths");
  await expect(page.getByTestId("explore-question")).toHaveCSS(
    "font-family",
    /Fira Sans/,
  );

  // No context layers and no planning link: the public map is the heat share.
  await expect(page.getByRole("group", { name: "Map shows" })).toHaveCount(0);
  await expect(page.getByTestId("explore-act")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Sign in to plan" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Log in" })).toBeVisible();
  // Old links to a context layer open the heat share instead.
  await page.goto(
    "/explore?frame=geo-ke&outcome=lbw&layer=tmax&map=population&month=2026-08",
  );
  const legend = page.getByTestId("explore-legend");
  await expect(legend).toContainText("Observed heat share");
  await expect(legend).toContainText("Aug 2026 · Copernicus ERA5");
  await expect(page).toHaveTitle("Explore | CHART");
  expect(api.requests.some((item) => /\/climate\?|layer=tmax/.test(item))).toBe(false);
  expect(api.requests.some((item) => item.includes("measure=under5"))).toBe(false);
  await page.screenshot({
    path: "../outputs/e2e/web/explore-public-frame.png",
    fullPage: true,
  });
});

test("search reaches the other country, and Back walks the drill-down", async ({
  page,
}) => {
  const { api } = await openExplore(page, "frame=geo-ke&outcome=lbw");
  // Regression: a list opening under a resting pointer highlighted the row
  // under it, so Enter picked that row instead of the best match.
  const search0 = page.getByRole("combobox", { name: "Search places" });
  const box = await search0.boundingBox();
  if (!box) throw new Error("search box not laid out");
  await page.mouse.move(box.x + 40, box.y + box.height + 60);
  await search0.fill("a");
  const best = (
    await page.getByRole("option").first().locator("span").innerText()
  ).trim();
  await expect(page.getByRole("option")).not.toHaveCount(1);
  await search0.press("Enter");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(best);

  // An empty search lists the areas of the place being viewed.
  const search = page.getByRole("combobox", { name: "Search places" });
  await search.focus();
  // (The pick above was India, so its areas are listed.)
  await expect(page.getByRole("listbox")).toContainText(`Areas in ${best}`);
  await expect(page.getByRole("option", { name: /Madhya Pradesh/ })).toBeVisible();
  // Typing reaches India too; picking it moves the whole view there.
  await search.fill("bhop");
  await page.getByRole("option", { name: /Bhopal Division/ }).click();
  await expect(
    page.getByRole("heading", { level: 1, name: "Bhopal Division" }),
  ).toBeVisible();
  await expect(page).toHaveURL(/frame=geo-in-mp&place=geo-in-mp-bhopal/);
  // Up from a selection, then up a level: the state outlined in India.
  await page.getByRole("button", { name: "↑ All of Madhya Pradesh" }).click();
  await expect(
    page.getByRole("heading", { level: 1, name: "Madhya Pradesh" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "↑ Up to India" }).click();
  await expect(page).toHaveURL(/frame=geo-in&place=geo-in-mp/);
  await page.goBack();
  await page.goBack();
  await expect(page).toHaveURL(/frame=geo-in-mp&place=geo-in-mp-bhopal/);
  await expect(
    page.getByRole("group", { name: "Country" }).getByRole("button", { name: "India" }),
  ).toHaveAttribute("aria-pressed", "true");

  expect(api.requests.some((path) => path.includes("/actions"))).toBe(false);
  // The public view offers no planning link; Log in is in the header.
  await expect(page.getByTestId("explore-act")).toHaveCount(0);
});

test("public Explore shows no population, in the panel or the hover card", async ({
  page,
}) => {
  const { api } = await openExplore(
    page,
    "frame=geo-ke&place=geo-ke-kajiado&outcome=lbw",
  );
  await expect(page.getByTestId("explore-estimate")).toBeVisible();
  await expect(page.getByTestId("explore-people")).toHaveCount(0);
  await expect(page.getByText(/WorldPop|People \(/)).toHaveCount(0);
  // Nor the old model footnote under the panel.
  await expect(page.getByText(/Estimates come from fitted/)).toHaveCount(0);

  // The hover card keeps the area's figure and rank, without people.
  const map = page.getByTestId("explore-map");
  const box = await map.boundingBox();
  if (!box) throw new Error("map not laid out");
  // Selected Kajiado fills the view, so the middle of the map is Kajiado.
  await page.waitForTimeout(800);
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  const hover = page.getByTestId("explore-hover");
  await expect(hover).toContainText("Kajiado");
  await expect(hover).toContainText("of low-birth-weight births");
  await expect(hover).not.toContainText("under five");
  await expect(hover).not.toContainText("WorldPop");
  await page.screenshot({ path: "../outputs/e2e/web/explore-hover.png" });

  // Nothing asks for population counts until a click lands outside the map.
  expect(api.requests.some((item) => item.includes("/population"))).toBe(false);
});

test("the next six months: forecast map, months and the place's range", async ({
  page,
}) => {
  const { api } = await openExplore(
    page,
    "frame=geo-ke&place=geo-ke-kajiado&outcome=lbw",
  );
  const months = ["2026-10", "2026-11", "2026-12", "2027-01", "2027-02", "2027-03"];
  api.on(/^\/api\/chart\/heat-outlook\/geo-ke\/forecast\/map$/, (route, url) => {
    const month = url.searchParams.get("month") ?? months[0];
    return json(route, {
      ...fixtures.mapFrame,
      outcome: "lbw",
      month,
      metric: "heat_attributable_share_forecast_month",
      issue: "2026-10",
      months,
      ranges: Object.fromEntries(
        fixtures.mapFrame.areas.map((area) => [area.geography_id, [8, 16]]),
      ),
      tmax_c: Object.fromEntries(
        fixtures.mapFrame.areas.map((area) => [area.geography_id, 29.4]),
      ),
      areas: fixtures.mapFrame.areas.map((area, index) => ({
        ...area,
        value_percent: month === "2026-11" ? 20 : 10 + (index % 5),
        missing_reason: null,
      })),
    });
  });
  api.on(/^\/api\/chart\/heat-outlook\/geo-ke-kajiado\/forecast$/, (route) =>
    json(route, {
      geography_id: "geo-ke-kajiado",
      outcome: "lbw",
      issue: "2026-10",
      selector: "P",
      selectors: ["P"],
      systems: ["ecmwf 51", "ukmo 610", "dwd 22"],
      source: "Copernicus C3S multi-system seasonal forecast",
      source_uri:
        "https://cds.climate.copernicus.eu/datasets/seasonal-postprocessed-single-levels",
      method: "normal plus anomaly",
      months: months.map((month, index) => ({
        month,
        tmax_c: 28 + index / 2,
        tmax_low_c: 27.5 + index / 2,
        tmax_high_c: 28.6 + index / 2,
        value_percent: 12 + index,
        low_percent: 9 + index,
        high_percent: 15 + index,
        // The model's own interval: firm in October, wide in November.
        ratio:
          index < 2
            ? {
                kind: "odds_ratio",
                value: 1.2,
                low: index === 0 ? 1.05 : 0.6,
                high: index === 0 ? 1.4 : 4.5,
                precision: index === 0 ? "high" : "moderate",
              }
            : null,
      })),
    }),
  );
  await page.reload();

  // On Observed nothing of the forecast shows but its tab.
  const panel = page.getByTestId("explore-forecast");
  const estimate = page.getByTestId("explore-estimate");
  await expect(estimate).toContainText("2026");
  await expect(panel).toHaveCount(0);
  await expect(page.getByRole("group", { name: "Forecast month" })).toHaveCount(0);

  // Choosing it: the figure at the top becomes the month ahead's, with its
  // range across systems; the past months and their pickers give way, and
  // the six coming months follow - a row of months, then the line.
  await page.getByRole("tab", { name: "Forecasted" }).click();
  await expect(estimate).toContainText("12.0%");
  await expect(estimate).toContainText("Oct 2026 forecast");
  await expect(estimate).toContainText("Range 9.0%–15.0% across 3 forecast systems");
  // The month's precision, from the model's own interval, like an observed one.
  const forecastPrecision = estimate.getByRole("button", { name: /precision means/ });
  await expect(forecastPrecision).toHaveAccessibleName("What high precision means");
  await expect(page.getByTestId("explore-ratio")).toContainText("95% CI 1.05–1.40");
  // The seasonal cycle stays as context: the place's average year.
  await expect(page.getByTestId("explore-seasonal-cycle")).toContainText(
    "average year",
  );
  await expect(page.getByRole("group", { name: /^Months in / })).toHaveCount(0);
  await expect(page.getByTestId("explore-projection")).toHaveCount(0);
  await expect(panel.getByRole("img", { name: /next six months/ })).toBeVisible();
  const chips = panel.getByRole("group", { name: "Months ahead" }).getByRole("button");
  await expect(chips).toHaveCount(6);
  await expect(chips.first()).toHaveText("Oct2026");
  await expect(chips.nth(1)).toHaveText("Nov");
  await expect(chips.nth(3)).toHaveText("Jan2027");
  await expect(panel).toContainText("Oct 2026: 12.0%");
  await expect(panel).toContainText("(9.0%–15.0%)");
  await expect(panel).toContainText("3 forecast systems");
  await expect(panel.getByRole("link", { name: "Copernicus C3S" })).toBeVisible();
  // Pointing at a month reads it out.
  await chips.nth(2).hover();
  await expect(panel).toContainText("Dec 2026: 14.0%");
  await expect(chips.first()).toHaveAttribute("aria-pressed", "true");
  // Right under the tabs and the figure, the six months in one row.
  const picker = page.getByRole("group", { name: "Forecast month" });
  const months6 = picker.getByRole("button");
  await expect(months6).toHaveText(["Oct", "Nov", "Dec", "Jan", "Feb", "Mar"]);
  await expect(months6.first()).toHaveAttribute("aria-pressed", "true");
  await expect(months6.nth(3)).toHaveAttribute("title", "Jan 2027");
  const rows = await months6.evaluateAll(
    (items) =>
      new Set(items.map((item) => Math.round(item.getBoundingClientRect().top))).size,
  );
  expect(rows).toBe(1);
  const heroBox = (await estimate.boundingBox())!;
  const pickerBox = (await picker.boundingBox())!;
  expect(pickerBox.y).toBeGreaterThan(heroBox.y);
  expect(pickerBox.y - (heroBox.y + heroBox.height)).toBeLessThan(40);
  await picker.screenshot({ path: "../outputs/e2e/web/explore-forecast-picker.png" });
  await expect(page.getByTestId("explore-legend")).toContainText(
    "Oct 2026 · Copernicus C3S forecast",
  );
  await chips.nth(1).click();
  await expect(page).toHaveURL(/view=forecast.*month=2026-11/);
  await expect(chips.nth(1)).toHaveAttribute("aria-pressed", "true");
  await expect(estimate).toContainText("Nov 2026 forecast");
  await expect(forecastPrecision).toHaveAccessibleName("What moderate precision means");
  await expect(page.getByTestId("explore-ratio")).toContainText("95% CI 0.60–4.50");
  // The row picks too, and the line follows.
  await months6.nth(2).click();
  await expect(page).toHaveURL(/view=forecast.*month=2026-12/);
  await expect(chips.nth(2)).toHaveAttribute("aria-pressed", "true");
  await expect
    .poll(() =>
      api.requests.some((item) =>
        item.includes("forecast/map?outcome=lbw&month=2026-11"),
      ),
    )
    .toBe(true);
  await panel.screenshot({ path: "../outputs/e2e/web/explore-forecast-line.png" });

  // On a phone the six months stay on one row inside the panel.
  await page.setViewportSize({ width: 390, height: 860 });
  await expect(chips).toHaveCount(6);
  const box = await panel.boundingBox();
  const tops = new Set<number>();
  for (const chip of await chips.all()) {
    const chipBox = await chip.boundingBox();
    expect(chipBox).not.toBeNull();
    tops.add(Math.round(chipBox!.y));
    expect(chipBox!.x).toBeGreaterThanOrEqual(box!.x);
    expect(chipBox!.x + chipBox!.width).toBeLessThanOrEqual(box!.x + box!.width + 1);
  }
  expect(tops.size).toBe(1);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBe(true);
  await panel.screenshot({ path: "../outputs/e2e/web/explore-forecast-phone.png" });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.screenshot({
    path: "../outputs/e2e/web/explore-forecast.png",
    fullPage: true,
  });
});

test("a low-precision estimate shows a Low badge and reads softer", async ({
  page,
}) => {
  await openExplore(page, "frame=geo-ke&outcome=lbw");
  await page.route("**/api/chart/heat-outlook/geo-ke/observed?**", (route) => {
    const body = structuredClone(observedFixtures.observed["geo-ke|lbw|P|latest"]);
    (body.estimate as { ratio: unknown }).ratio = {
      kind: "odds_ratio",
      value: 1.6,
      low: 0.9,
      high: 5.4,
      precision: "low",
    };
    return json(route, body);
  });
  await page.reload();

  const estimate = page.getByTestId("explore-estimate");
  const badge = estimate.getByRole("button", { name: "What low precision means" });
  await expect(badge).toContainText("Low");
  await expect(page.getByTestId("explore-ratio")).toHaveText(
    "Odds ratio 1.60 (95% CI 0.90–5.40)",
  );
  // The figure itself reads softer (a lighter maroon).
  await expect(estimate.locator("[data-precision='low']")).not.toHaveCSS(
    "color",
    "rgb(85, 17, 31)",
  );
  // The badge opens the levels, the low one marked.
  await badge.click();
  await expect(page.getByRole("dialog")).toContainText(/low/i);
  await page.screenshot({ path: "../outputs/e2e/web/explore-precision-card.png" });
  await page.keyboard.press("Escape");
  await estimate.screenshot({ path: "../outputs/e2e/web/explore-precision-low.png" });
});

test("a click outside the covered places offers a way to bring CHART there", async ({
  page,
}) => {
  const { api } = await openExplore(page, "frame=geo-ke&outcome=lbw");
  // Coverage is read from each country's own outline (its population map).
  api.on(/^\/api\/chart\/heat-outlook\/[^/]+\/population$/, (route) =>
    json(route, {
      ...fixtures.mapFrame,
      metric: "population_density",
      unit: "people_per_km2",
      year: 2025,
      measure: "total",
      source: "WorldPop",
      source_uri: "https://hub.worldpop.org/project/categories?id=3",
      license: "CC BY 4.0",
      counts: {},
    }),
  );
  const map = page.getByTestId("explore-map");
  await expect(map.locator("canvas")).toBeVisible();
  await expect(page.getByTestId("explore-estimate")).toBeVisible();

  // The map's corner is Uganda and South Sudan: not a place CHART covers.
  await map.click({ position: { x: 12, y: 12 } });
  const card = page.getByTestId("explore-outside");
  await expect(card).toContainText("CHART isn’t here yet");
  await expect(card).toContainText("Kenya and Madhya Pradesh");
  const link = card.getByRole("link", { name: /Help bring CHART here/ });
  await expect(link).toHaveAttribute(
    "href",
    /^\/support\?near=-?\d+\.\d{2},-?\d+\.\d{2}$/,
  );
  await page.screenshot({ path: "../outputs/e2e/web/explore-outside.png" });
  await card.getByRole("button", { name: "Close" }).click();
  await expect(card).toHaveCount(0);

  // The support page: what is covered, three ways to help, and a way to write.
  await map.click({ position: { x: 12, y: 12 } });
  await card.getByRole("link", { name: /Help bring CHART here/ }).click();
  await expect(page).toHaveURL(/\/support\?near=/);
  await expect(
    page.getByRole("heading", { level: 1, name: "Bring CHART to your area" }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { level: 2 })).toHaveText([
    "Share health data",
    "Climate and modelling work",
    "Partner or fund",
  ]);
  await expect(
    page.getByText(/You were looking near \d+\.\d° [NS], \d+\.\d° [EW]/),
  ).toBeVisible();
  const mail = page.getByRole("link", { name: "Get in touch" });
  await expect(mail).toHaveAttribute("href", /^mailto:info@scopeimpact\.fi\?subject=/);
  expect(decodeURIComponent((await mail.getAttribute("href")) ?? "")).toContain(
    "Area: near ",
  );
  await page.screenshot({ path: "../outputs/e2e/web/support.png", fullPage: true });
  await page.getByRole("link", { name: "Back to the map" }).click();
  await expect(page).toHaveURL(/\/explore/);
});

test("the support page ignores a malformed point", async ({ page }) => {
  await page.goto("/support?near=<script>");
  await expect(page).toHaveTitle("Bring CHART to your area | CHART");
  await expect(
    page.getByRole("heading", { level: 1, name: "Bring CHART to your area" }),
  ).toBeVisible();
  await expect(page.getByText(/You were looking near/)).toHaveCount(0);
});

test("the first map load says so, then clears", async ({ page }) => {
  await openExplore(page, "frame=geo-ke&outcome=lbw");
  // Hold the map read until the message has been seen, then let it through.
  // Registered after the fake API's own route, so it runs first (the latest
  // route wins); before, the fake API answered at once and the message only
  // flashed, so the test caught it some runs and not others.
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/heat-outlook/geo-ke/observed/map**", async (route) => {
    await held;
    await route.fallback();
  });
  await page.reload();
  const loading = page.getByRole("status").filter({ hasText: "Loading map" });
  await expect(loading).toBeVisible();
  release();
  await expect(loading).toHaveCount(0);
  await expect(page.getByTestId("explore-estimate")).toBeVisible();
});

test("Explore fits a phone screen", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 860 });
  await openExplore(page, "frame=geo-ke&outcome=lbw");
  await expect(page.getByTestId("explore-estimate")).toBeVisible();
  // The figure's precision badge stays on screen.
  const row = page.getByTestId("explore-estimate");
  const badge = row.getByRole("button", { name: /precision means/ });
  await expect(badge).toBeVisible();
  const rowBox = (await row.boundingBox())!;
  const badgeBox = (await badge.boundingBox())!;
  expect(badgeBox.x + badgeBox.width).toBeLessThanOrEqual(rowBox.x + rowBox.width + 1);
  await row.screenshot({ path: "../outputs/e2e/web/explore-phone-precision.png" });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBe(true);
  await page.screenshot({
    path: "../outputs/e2e/web/explore-phone.png",
    fullPage: true,
  });
});

test("after the first map, Explore asks only for values and keeps the outlines", async ({
  page,
}) => {
  const { api } = await openExplore(page, "frame=geo-ke&outcome=lbw");
  const maps = () =>
    api.requests.filter((request) =>
      /^GET \/api\/chart\/heat-outlook\/geo-ke\/(observed\/map|map|climate|forecast\/map)\?/.test(
        request,
      ),
    );
  await expect(page.getByTestId("explore-estimate")).toContainText("Aug 2026");
  // Population is not served for this fixture, so its read keeps no outlines;
  // the observed map is the first to bring them.
  await expect.poll(() => maps().length).toBeGreaterThan(0);
  // The first map of the country carries its outlines.
  expect(maps()[0]).not.toContain("geometry=false");

  await page.getByRole("tab", { name: "Projected" }).click();
  await expect
    .poll(() =>
      maps().some((request) => /\/geo-ke\/map\?.*geometry=false/.test(request)),
    )
    .toBe(true);

  // Drawn from the kept outlines: the county under the pointer still answers.
  await page.getByRole("combobox", { name: "Search places" }).fill("Kajiado");
  await page.getByRole("combobox", { name: "Search places" }).press("Enter");
  const map = page.getByTestId("explore-map");
  const box = (await map.boundingBox())!;
  await page.waitForTimeout(800);
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await expect(page.getByTestId("explore-hover")).toContainText("Kajiado");
  await page.screenshot({ path: "../outputs/e2e/web/explore-values-only.png" });
  // Only the first read of the frame brought outlines.
  expect(maps().filter((request) => !request.includes("geometry=false"))).toHaveLength(
    1,
  );
});

test("a place modelled only for the areas inside it says so", async ({ page }) => {
  // As MP's under-five release, fitted for each division and not the state:
  // the frame has no observed estimate of its own, its counties do.
  await page.route("https://tiles.openfreemap.org/**", (route) => route.abort());
  await installKenya(page);
  await page.route(/\/api\/chart\/heat-outlook\/geo-ke\/observed\?/, (route) =>
    json(route, { error: "OBSERVED_NOT_AVAILABLE" }, 404),
  );
  await page.goto("/explore?frame=geo-ke&outcome=lbw");
  await expect(page.getByTestId("explore-estimate")).toContainText(
    "Estimated for each county, not Kenya as a whole. Choose one on the map.",
  );
  // A county answers for itself.
  const search = page.getByRole("combobox", { name: "Search places" });
  await search.fill("Kaji");
  await search.press("Enter");
  await expect(page.getByTestId("explore-estimate")).not.toContainText(
    "Estimated for each",
  );
});

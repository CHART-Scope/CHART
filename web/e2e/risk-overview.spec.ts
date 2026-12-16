import { expect, test, type Page } from "@playwright/test";

import { json } from "./support/fakeApi";
import { fixtures, installKenya, type KenyaApi } from "./support/kenya";

// The risk overview (design frames 08a–08c): Observed, Forecasted and
// Projected are one panel whose controls, figures and map trade places
// without the layout moving.

const months = ["2026-11", "2026-12", "2027-01", "2027-02", "2027-03", "2027-04"];
const panel = (page: Page) => page.getByTestId("heat-outlook");

/** The C3S forecast for Kajiado, as the forecast API serves it. */
function serveForecast(api: KenyaApi) {
  api.on(/^\/api\/chart\/heat-outlook\/geo-ke\/forecast\/map$/, (route, url) => {
    const month = url.searchParams.get("month") ?? months[0];
    return json(route, {
      ...fixtures.mapFrame,
      outcome: "lbw",
      month,
      metric: "heat_attributable_share_forecast_month",
      issue: "2026-11",
      months,
      ranges: {},
      tmax_c: {},
      areas: fixtures.mapFrame.areas.map((area) => ({
        ...area,
        value_percent: month === "2026-12" ? 21 : 9,
        missing_reason: null,
      })),
    });
  });
  api.on(/^\/api\/chart\/heat-outlook\/geo-ke-kajiado\/forecast$/, (route) =>
    json(route, {
      geography_id: "geo-ke-kajiado",
      outcome: "lbw",
      issue: "2026-11",
      selector: "P",
      selectors: ["P"],
      systems: ["ecmwf 51", "ukmo 610"],
      source: "Copernicus C3S multi-system seasonal forecast",
      source_uri: "https://cds.climate.copernicus.eu",
      method: "normal plus anomaly",
      months: months.map((month, index) => ({
        month,
        tmax_c: 28 + index,
        tmax_low_c: 27 + index,
        tmax_high_c: 29 + index,
        value_percent: 12 + index,
        low_percent: 10 + index,
        high_percent: 14 + index,
        ratio: {
          kind: "odds_ratio",
          value: 1.2,
          low: index === 0 ? 1.05 : 0.6,
          high: index === 0 ? 1.4 : 4.5,
          precision: index === 0 ? "high" : "moderate",
        },
      })),
    }),
  );
  // Garissa has no forecast saved.
  api.on(/^\/api\/chart\/heat-outlook\/geo-ke-garissa\/forecast$/, (route) =>
    json(route, { detail: "FORECAST_NOT_AVAILABLE" }, 404),
  );
}

test("the three tabs swap figures and map in place; the forecast follows its month", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const api = await installKenya(page);
  serveForecast(api);
  await page.goto("/dashboard/geo-ke?admin_unit=geo-ke-kajiado&outcome=lbw");

  const outlook = panel(page);
  // The left card explains the risk in the design's words.
  await expect(
    page.getByText(
      "Exposure to extreme heat directly increases the risk of low birth weight (LBW) for pregnant women, while maintaining a cooler environment significantly reduces this risk.",
    ),
  ).toBeVisible();
  await expect(page.getByText(/does not by itself establish causality/)).toHaveCount(0);
  const tabs = outlook.getByRole("tab");
  await expect(tabs).toHaveText(["Observed", "Forecasted", "Projected"]);
  await expect(outlook.getByRole("tab", { name: "Observed" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  const estimate = outlook.getByTestId("outlook-estimate");
  await expect(estimate).toContainText("may be attributable to heat exposure.");
  await expect(outlook.getByText("No data yet")).toBeVisible();
  // Every tab's figures and map load with the first, so switching is instant.
  const forecastReads = /\/heat-outlook\/geo-ke(-kajiado)?\/forecast(\/map)?\?/;
  await expect
    .poll(() => api.requests.filter((request) => forecastReads.test(request)).length)
    .toBe(2);
  const map = outlook.locator('svg[role="group"]');
  await expect(map).toHaveCount(1);
  // Mark the map: switching tab must recolour it, never replace it.
  await map.evaluate((element) => element.setAttribute("data-e2e-kept", "map"));
  const observedMap = await map.boundingBox();
  const observedFigures = await outlook
    .getByRole("img", { name: /of 100/ })
    .boundingBox();

  await outlook.getByRole("tab", { name: "Forecasted" }).click();
  await expect(page).toHaveURL(/view=forecast/);
  // Answered from what was already loaded: no new forecast request, no
  // placeholder, the same map element.
  expect(api.requests.filter((request) => forecastReads.test(request))).toHaveLength(2);
  await expect(outlook.locator('svg[data-e2e-kept="map"]')).toHaveCount(1);
  await expect(estimate).toContainText(
    "At a forecasted maximum temperature of 28.0 °C in Nov 2026, 12.0% of low birth weight cases in Kajiado County may be attributable to heat exposure.",
  );
  await expect(estimate).toContainText("Forecast-system range 10.0 to 14.0%");
  await expect(estimate.getByRole("button", { name: /High/ })).toBeVisible();
  // No source line on any tab; the forecast issue is kept out of sight.
  await expect(outlook.getByText(/Forecasted · /)).toHaveCount(0);
  await expect(outlook).toHaveAttribute("data-release", "2026-11");
  await expect(
    outlook.getByText(
      "Forecasts are available for the next 6 months (Nov 2026 – Apr 2027).",
    ),
  ).toBeVisible();
  // Only the six forecast months, the year as text on the first and on
  // January; no year dropdown and no greyed months.
  const forecastMonths = outlook.getByRole("group", { name: "Forecast month" });
  await expect(forecastMonths.getByRole("button")).toHaveText([
    "Nov 2026",
    "Dec",
    "Jan 2027",
    "Feb",
    "Mar",
    "Apr",
  ]);
  await expect(outlook.getByRole("combobox", { name: "Year" })).toHaveCount(0);
  await expect(outlook.getByText("Outside forecast window")).toHaveCount(0);
  // The dashboard shows data, not a plan: plans are saved from Configure plan.
  await expect(page.getByRole("button", { name: "Save plan" })).toHaveCount(0);
  // Same panel, same columns: the map is not remounted or moved sideways.
  await expect(outlook.locator("#heat-outlook-title")).toContainText("Kajiado County");
  await expect(map).toHaveCount(1);
  const forecastMap = await map.boundingBox();
  expect(Math.abs(forecastMap!.x - observedMap!.x)).toBeLessThan(4);
  expect(Math.abs(forecastMap!.width - observedMap!.width)).toBeLessThan(8);
  const forecastFigures = await outlook
    .getByRole("img", { name: /of 100/ })
    .boundingBox();
  expect(Math.abs(forecastFigures!.x - observedFigures!.x)).toBeLessThan(1);

  await forecastMonths.getByRole("button", { name: "Dec", exact: true }).click();
  await expect(page).toHaveURL(/forecast_month=2026-12/);
  await expect(estimate).toContainText("in Dec 2026, 13.0% of low birth weight cases");
  await expect(estimate.getByRole("button", { name: /Moderate/ })).toBeVisible();
  await expect(
    outlook.getByRole("img", { name: "13 of 100 newborn figures highlighted" }),
  ).toBeVisible();
  await expect
    .poll(() =>
      api.requests.some((request) =>
        /geo-ke\/forecast\/map\?.*month=2026-12/.test(request),
      ),
    )
    .toBe(true);
  await page.waitForTimeout(400);
  await page.screenshot({
    path: "../outputs/e2e/web/risk-overview-forecast.png",
    fullPage: true,
  });

  // The forecast month survives a reload.
  await page.reload();
  await expect(estimate).toContainText("in Dec 2026, 13.0%");

  // A county without a forecast keeps the tab and says so.
  await outlook.getByRole("button", { name: /^Garissa: / }).click();
  await page.waitForURL(/admin_unit=geo-ke-garissa/);
  await expect(outlook.getByRole("status")).toContainText(
    "No seasonal forecast is available for this place yet.",
  );
  await expect(outlook.getByRole("tab", { name: "Forecasted" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  expect(api.unhandled).toEqual([]);
});

test("projected: time horizon, emission scenario cards and reference period", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const api = await installKenya(page);
  await page.goto(
    "/dashboard/geo-ke?admin_unit=geo-ke-kajiado&outcome=lbw&view=projection",
  );

  const outlook = panel(page);
  const labels = outlook.locator("[class*='controlLabel']");
  // Only the whole pregnancy is on in Settings, so it has no row.
  await expect(outlook.getByRole("combobox", { name: "Pregnancy window" })).toHaveCount(
    0,
  );
  // Exactly the three rows of the user flow: one time horizon (no separate
  // period length), the emission scenario and the reference period.
  await expect(labels).toHaveText([
    "Time horizon",
    "Emission scenario",
    "Reference period",
  ]);
  const scenarios = outlook.getByRole("group", { name: "Emission scenario" });
  await expect(scenarios.getByRole("button")).toHaveText([
    "Low emissionsSSP1-2.6",
    "Medium-high emissionsSSP3-7.0",
    "High emissionsSSP5-8.5",
  ]);
  // The published scenario is pressed; picking another asks for it (the
  // Kenya fixture answers every scenario with the published one).
  await expect(
    scenarios.getByRole("button", { name: "High emissions SSP5-8.5" }),
  ).toHaveAttribute("aria-pressed", "true");
  await scenarios.getByRole("button", { name: "Low emissions SSP1-2.6" }).click();
  await expect(page).toHaveURL(/scenario=ssp126/);
  await expect
    .poll(() => api.requests.some((request) => request.includes("scenario=ssp126")))
    .toBe(true);
  await expect(outlook.getByTestId("outlook-estimate")).toContainText(
    "At a projected average annual maximum temperature of",
  );
  await page.waitForTimeout(400);
  await page.screenshot({
    path: "../outputs/e2e/web/risk-overview-projected.png",
    fullPage: true,
  });
  expect(api.unhandled).toEqual([]);
});

test("filter bar: labelled dropdowns, health domain, Configure plan opens the wizard", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const api = await installKenya(page);
  // The actions page reads the place's heat-season calendar for its Gantt.
  api.on(/^\/api\/chart\/heat-seasons\/geo-ke-kajiado$/, (route) =>
    json(route, {
      geography_id: "geo-ke-kajiado",
      name: "Kajiado",
      level_label: "County",
      parent_id: "geo-ke",
      depth: 1,
      own: null,
      months: "dddaaaabbbbd",
      state: "official",
      inherited_from: null,
      source: "Kenya Meteorological Department",
    }),
  );
  await page.goto("/dashboard/geo-ke?admin_unit=geo-ke-kajiado&outcome=lbw");

  const bar = page.getByRole("group", { name: "Dashboard context" });
  for (const name of ["County", "Climate hazard", "Health domain", "Health outcome"])
    await expect(bar.getByRole("combobox", { name, exact: true })).toBeVisible();
  const domain = bar.getByRole("combobox", { name: "Health domain", exact: true });
  await expect(domain).toContainText("Maternal and child health");
  await domain.click();
  await expect(
    page.getByRole("option", { name: "Vector borne diseases (coming soon)" }),
  ).toHaveAttribute("aria-disabled", "true");
  await page.keyboard.press("Escape");

  // Recommended actions: three season columns, each card tagged with its
  // department and status.
  const actions = page.getByRole("region", { name: "Before heat season" });
  await expect(
    actions.getByRole("heading", { name: "Before heat season" }),
  ).toBeVisible();
  await expect(page.getByRole("region", { name: "During heat season" })).toBeVisible();
  await expect(page.getByRole("region", { name: "After heat season" })).toBeVisible();
  await expect(actions.getByRole("button").first()).toContainText("Not started");

  // Configure plan opens the plan wizard (canvas frame 10) on the place shown.
  await bar.getByRole("link", { name: "Configure plan" }).click();
  await page.waitForURL(/\/dashboard\/geo-ke\/configure\?/);
  const url = new URL(page.url());
  expect(url.searchParams.get("outcome")).toBe("lbw");
  expect(url.searchParams.get("admin_unit")).toBe("geo-ke-kajiado");
  await expect(
    page.getByRole("heading", { level: 2, name: "Timeline of focus" }),
  ).toBeVisible();
  await expect(page.getByLabel("Plan name")).toHaveValue(/^Kajiado heat-health plan/);

  await page.goto("/dashboard/geo-ke/actions?outcome=lbw&admin_unit=geo-ke-kajiado");
  const view = page.getByRole("group", { name: "View" });
  await expect(view.getByRole("button", { name: "List" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await view.getByRole("button", { name: "Gantt chart" }).click();
  await expect(page).toHaveURL(/view=gantt/);
  await page.screenshot({
    path: "../outputs/e2e/web/risk-overview-actions-gantt.png",
    fullPage: true,
  });
  expect(api.unhandled).toEqual([]);
});

test("switching county keeps the card, the figures and the actions on screen", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const api = await installKenya(page);
  // Slow Garissa's answers so the switch can be watched.
  for (const pattern of [
    /^\/api\/chart\/heat-outlook\/geo-ke-garissa\/observed$/,
    /^\/api\/chart\/heat-outlook\/geo-ke-garissa\/capabilities$/,
  ])
    api.on(pattern, async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 800));
      await route.fallback();
    });
  await page.goto("/dashboard/geo-ke?admin_unit=geo-ke-kajiado&outcome=lbw");
  const outlook = panel(page);
  const estimate = outlook.getByTestId("outlook-estimate");
  await expect(estimate).toContainText("Kajiado");
  const actions = page.getByRole("region", { name: "Before heat season" });
  await expect(actions.getByRole("button").first()).toBeVisible();

  // Watch the page: the card must not be replaced, and the figures and the
  // actions must never disappear while Garissa loads.
  await page.evaluate(() => {
    const w = window as unknown as Record<string, unknown>;
    const card = document.querySelector('[data-testid="heat-outlook"]');
    w.__card = card;
    w.__blanked = [];
    const observer = new MutationObserver(() => {
      const blanked = w.__blanked as string[];
      if (document.querySelector('[data-testid="heat-outlook"]') !== card)
        blanked.push("card replaced");
      if (!document.querySelector('[data-testid="outlook-estimate"]'))
        blanked.push("figures blank");
      const before = [...document.querySelectorAll("section")].find(
        (section) => section.getAttribute("aria-label") === "Before heat season",
      );
      if (!before || before.querySelectorAll("button").length === 0)
        blanked.push("actions empty");
    });
    observer.observe(document.body, { childList: true, subtree: true });
  });

  await outlook.getByRole("button", { name: /^Garissa: / }).click();
  await page.waitForURL(/admin_unit=geo-ke-garissa/);
  await expect(estimate).toContainText("Garissa");
  const blanked = await page.evaluate(() => [
    ...new Set((window as unknown as { __blanked: string[] }).__blanked),
  ]);
  expect(blanked).toEqual([]);
  expect(api.unhandled).toEqual([]);
});

test("the map heading names the place it frames on every tab", async ({ page }) => {
  const api = await installKenya(page);
  serveForecast(api);
  await page.goto("/dashboard/geo-ke?admin_unit=geo-ke-kajiado&outcome=lbw");
  const outlook = panel(page);
  const heading = outlook.getByRole("heading", { name: /^Risk across / });
  // Kajiado is selected; the map frames Kenya's counties.
  for (const tab of ["Observed", "Forecasted", "Projected"]) {
    await outlook.getByRole("tab", { name: tab }).click();
    await expect(heading).toHaveText(
      "Risk across counties in Kenya · area-level estimates",
    );
  }
});

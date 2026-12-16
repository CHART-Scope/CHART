import { readFile } from "node:fs/promises";

import { expect, test, type Page } from "@playwright/test";

import { filledTemplate, frames, installVra } from "./support/vra";

// The vulnerability assessment in the browser: the real Next build against the
// in-memory VRA service (support/vra.ts), which validates uploads and scores
// runs the way the contract says the API does. Covered here: the page's map,
// ranking and drill-down; the empty state; an admin's upload with rejected
// rows, then a run that the page then shows; what a planner is denied; a
// country switch moving the frame (and a frame outside the planner's area
// refused); and the phone layout.

const evidence = "../outputs/e2e/web/vra";
const planner = { who: { role: "planning_lead" as const, places: ["/india"] } };
const MP = "geo-in-madhya-pradesh";

const ranking = (page: Page) => page.getByRole("list", { name: /by risk$/ });
/** The selected area in the ranking's place. */
const areaPanel = (page: Page, name: string | RegExp) =>
  page.getByRole("region", { name }).filter({ has: page.getByText("← Ranking") });
/** The area's full detail: the innermost region that holds "Area detail"
 * (the why page is itself a region around it). */
const detail = (page: Page) =>
  page
    .getByRole("region", { name: /./ })
    .filter({ has: page.getByText("Area detail", { exact: true }) })
    .last();
const card = (page: Page) =>
  page.getByRole("region", { name: "Indicator values per area" });

async function choose(page: Page, label: string, option: string) {
  await page.getByRole("combobox", { name: label, exact: true }).click();
  await page.getByRole("option", { name: option, exact: true }).click();
}

async function noSidewaysScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

test("an assessed state shows its map, its ranking and one area opened up", async ({
  page,
}) => {
  const api = await installVra(page, { ...planner, assessed: ["mp"] });
  // "Vulnerability & resilience" is in the sidebar and opens the planning
  // area's state, not India.
  await page.goto("/learning");
  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Vulnerability & resilience" })
    .click();
  await page.waitForURL(new RegExp(`/vulnerability/${MP}$`));

  await expect(
    page.getByRole("heading", {
      level: 1,
      name: "Vulnerability and resilience · Madhya Pradesh",
    }),
  ).toBeVisible();
  // No lede and no footer line: the title, the summary card and the views say it all.
  await expect(page.getByText(/Pick a view, then select/)).toHaveCount(0);
  await expect(page.getByText(/^Assessed \d+ \w+ 20\d\d/)).toHaveCount(0);
  // The summary card: how the scored divisions split by class, and who leads.
  const summary = page.getByRole("region", {
    name: "Climate risk to health across 9 divisions",
  });
  await expect(
    summary.getByRole("list", { name: "Areas by class" }).getByRole("listitem"),
  ).toHaveText([
    /^\d very high$/,
    /^\d high$/,
    /^\d moderate$/,
    /^\d low$/,
    /^\d very low$/,
  ]);
  await expect(summary).toContainText(/^.*Highest: [^,]+, [^,]+, [^,]+\.$/);
  // The views: the composite and each component, one at a time.
  await expect(page.getByRole("tablist", { name: "View" }).getByRole("tab")).toHaveText(
    ["Risk", "Hazard", "Exposure", "Sensitivity", "Adaptive capacity"],
  );
  // The place picker is the dashboard's, without the model pickers.
  await expect(page.getByRole("combobox", { name: "State", exact: true })).toHaveText(
    /Madhya Pradesh/,
  );
  await expect(page.getByRole("combobox", { name: "Health outcome" })).toHaveCount(0);

  // Map: every division drawn and named, coloured by the run's classes, legend by class.
  const shapes = page.locator("svg path[data-interactive]");
  await expect(shapes).toHaveCount(10);
  const names = page.getByRole("region", { name: "Map" }).locator("svg text");
  await expect(names).toHaveCount(10);
  await expect(names.filter({ hasText: /^Bhopal$/ })).toHaveCount(1);
  await expect(names.first()).toHaveCSS("font-family", /Fira Sans/);
  await expect(names.first()).toHaveCSS("pointer-events", "none");
  const legend = page.getByRole("group", { name: "Risk: highlight a class" });
  for (const label of [
    "Very low",
    "Low",
    "Moderate",
    "High",
    "Very high",
    "Unavailable",
  ])
    await expect(
      legend.getByRole("button", { name: label, exact: true }),
    ).toBeVisible();
  // Shahdol has no exposure data: drawn, not omitted, and said why.
  await expect(
    page.getByRole("button", { name: /^Shahdol Division: Insufficient data/ }),
  ).toBeVisible();

  // Ranking: nine ranked, the unscored division last.
  const rows = ranking(page).getByRole("listitem");
  await expect(rows).toHaveCount(10);
  await expect(rows.first().getByRole("button")).toHaveAccessibleName(/^1\. /);
  await expect(rows.last()).toContainText("Shahdol Division");
  await expect(rows.last()).toContainText("Not scored");
  // "Highest risk first": rank, name and class, a search, and the top pill in
  // the very-high colour. The score is in the row's name, not on the page.
  const rankCard = page.getByRole("region", { name: "Highest risk first" });
  await expect(rows.first().getByRole("button")).toHaveAccessibleName(
    /, Very high, risk \d\.\d\d$/,
  );
  const pill = rows.first().getByText("Very high", { exact: true });
  await expect(pill).toHaveCSS("height", "28px");
  await expect(pill).toHaveCSS("font-family", /Fira Sans/);
  await expect(pill).toHaveCSS("background-color", "rgb(85, 17, 31)");
  // Five quantile classes: the lowest-ranked scored division is "Very low",
  // its pill in the --color-seq-0 token with dark text in Fira Sans.
  const lowest = rows.nth(8);
  await expect(lowest.getByRole("button")).toHaveAccessibleName(
    /^9\. [^,]+, Very low, /,
  );
  const lowPill = lowest.getByText("Very low", { exact: true });
  const seq0 = await page.evaluate(() => {
    const probe = document.createElement("span");
    probe.style.background = "var(--color-seq-0)";
    document.body.append(probe);
    const colour = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return colour;
  });
  expect(seq0).not.toBe("rgba(0, 0, 0, 0)");
  await expect(lowPill).toHaveCSS("background-color", seq0);
  await expect(lowPill).toHaveCSS("color", "rgb(43, 45, 49)");
  await expect(lowPill).toHaveCSS("font-family", /Fira Sans/);
  await expect(rankCard).toContainText("All 10 divisions · scroll to see more");
  await page.screenshot({ path: `${evidence}/page-desktop.png`, fullPage: true });

  // Open the top-ranked division from the list: it takes the ranking's place,
  // beside the map, with its class, a one-sentence read and four component rows.
  const top = rows.first().getByRole("button");
  const topName = ((await top.getAttribute("aria-label")) ?? "").replace(
    /^1\. ([^,]+),.*$/,
    "$1",
  );
  await top.click();
  await page.waitForURL(/\?area=geo-in-madhya-pradesh-division-/);
  await expect(ranking(page)).toHaveCount(0);
  const opened = areaPanel(page, topName);
  await expect(opened.getByRole("heading", { level: 2, name: topName })).toBeVisible();
  await expect(opened.getByText("Very high risk")).toHaveCSS("height", "28px");
  await expect(opened).toContainText("Rank 1 of 9 for climate risk to health");
  await expect(opened).toContainText(
    /(Very high|High|Moderate|Low|Very low) (hazard|exposure|sensitivity)[^.]*cop(e|ing)\./,
  );
  const components = opened.getByRole("list", { name: "Component scores" });
  for (const label of ["Hazard", "Exposure", "Sensitivity", "Adaptive capacity"])
    await expect(
      components.getByRole("img", { name: new RegExp(`^${label} \\d\\.\\d\\d, `) }),
    ).toBeVisible();
  await expect(
    components.getByRole("img", { name: /^Adaptive capacity/ }).locator("span"),
  ).toHaveCSS("background-color", "rgb(56, 62, 233)");
  await expect(opened).toContainText("What stands out");
  await expect(opened.getByRole("button", { name: "Why, and what to do" })).toHaveCSS(
    "height",
    "40px",
  );
  await expect(opened.getByRole("button", { name: /indicator/ })).toHaveCount(0);
  await page.screenshot({ path: `${evidence}/area-panel-desktop.png`, fullPage: true });

  // "Every indicator", at the foot of the why page, opens the full detail there.
  await opened.getByRole("button", { name: "Why, and what to do" }).click();
  await page.waitForURL(/&view=why$/);
  await expect(page.getByText("Area detail", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Every indicator" }).click();
  const panel = detail(page);
  await expect(panel.getByRole("heading", { level: 2, name: topName })).toBeVisible();
  await expect(panel).toContainText(/Rank 1 of 9/);
  for (const label of [
    "Hazard",
    "Exposure",
    "Sensitivity",
    "Lack of adaptive capacity",
    "Vulnerability",
  ])
    await expect(panel.getByRole("meter", { name: label, exact: true })).toBeVisible();
  await expect(panel).toContainText("a longer bar always means more risk");
  await expect(panel).toContainText("Method: CEEW.");
  // What is known so far: one dot per indicator, grey while it has no data.
  const hazardRow = panel
    .getByRole("listitem")
    .filter({ has: page.getByRole("meter", { name: "Hazard", exact: true }) });
  await expect(hazardRow).toContainText(/\d+ of \d+ indicators have data so far/);
  await expect(hazardRow.locator("[data-known]").first()).toHaveCSS(
    "background-color",
    "rgb(43, 45, 49)",
  );
  // The maths behind each score, on hover or keyboard focus of its label.
  const hazardMath = hazardRow.getByRole("tooltip");
  await expect(hazardMath).toBeHidden();
  await hazardRow.getByRole("button", { name: "Hazard", exact: true }).hover();
  await expect(hazardMath).toBeVisible();
  await expect(hazardMath).toContainText(
    /^Hazard \d\.\d{2} = the sum of \d+ indicator scores \(.+\), scaled 0–1 across the compared areas/,
  );
  await expect(hazardMath).toContainText("has no data yet and adds nothing to the sum");
  const riskRow = panel
    .getByRole("listitem")
    .filter({ has: page.getByRole("meter", { name: "Risk", exact: true }) });
  await riskRow.getByRole("button", { name: "Risk", exact: true }).focus();
  await expect(riskRow.getByRole("tooltip")).toContainText(
    /^\(Hazard \d\.\d{2} \+ 0\.001\) × \(Exposure \d\.\d{2} \+ 0\.001\) × \d+\.\d+ = \d+\.\d{3}\./,
  );
  const vulnerabilityRow = panel
    .getByRole("listitem")
    .filter({ has: page.getByRole("meter", { name: "Vulnerability", exact: true }) });
  await vulnerabilityRow
    .getByRole("button", { name: "Vulnerability", exact: true })
    .focus();
  await expect(vulnerabilityRow.getByRole("tooltip")).toContainText(
    /^\(Sensitivity \d\.\d{2} \+ 0\.001\) ÷ \(adaptive capacity \d\.\d{2} \+ 0\.01\) = \d+\.\d+\./,
  );
  await page.screenshot({ path: `${evidence}/drilldown-math.png` });

  // Indicators as the design's list: full name, a bar against the other
  // areas, the value in its unit; period, method and source on the bar's
  // hover, never as columns. Grouped by component; adaptive-capacity scores
  // measure capacity.
  const table = panel.getByRole("group", { name: `Indicators for ${topName}` });
  await expect(table.getByRole("heading", { level: 4 })).toHaveText([
    /^Hazard\d+ of \d+ with data$/,
    /^Exposure\d+ of \d+ with data$/,
    /^Sensitivity\d+ of \d+ with data$/,
    /^Adaptive capacity\d+ of \d+ with data · scores measure capacity$/,
  ]);
  const heat = table.getByRole("listitem", {
    name: "Change in extreme hot days, 2015–2024 vs 1982–2011",
  });
  await expect(heat).toContainText(/-?\d+(\.\d)? days\/yr/);
  await expect(heat).toContainText("Uploaded");
  await expect(heat.getByRole("img")).toHaveAttribute("title", /2015-2024/);
  await expect(heat.getByRole("img")).toHaveAccessibleName(/more raises risk$/);
  const density = table.getByRole("listitem", { name: "Population density" });
  await expect(density).toContainText("persons/km²");
  await expect(density.getByRole("img")).toHaveAttribute(
    "title",
    /Census of India 2011/,
  );
  await expect(density.getByRole("link")).toHaveCount(0);
  // The same value everywhere scores 1 for every area, as in CEEW's workbook.
  const plan = table.getByRole("listitem", { name: "Heat action plan in place" });
  await expect(plan.getByRole("img")).toHaveAccessibleName(/100% of the way/);
  await expect(plan).not.toContainText("Excluded");
  await expect(plan).toContainText("Entered by hand");
  await expect(plan).toContainText("State level");
  // Indicators without data are hidden until asked for.
  const utci = table.getByRole("listitem", {
    name: "Mean daily maximum heat index on heat-stress days",
  });
  await expect(utci).toHaveCount(0);
  await panel
    .getByRole("button", { name: /^Show \d+ indicators without data$/ })
    .click();
  await expect(utci).toContainText("Missing");
  await expect(utci).toContainText("Higher is worse");
  await expect(
    table.getByRole("listitem", { name: "Women with 10+ years of schooling" }),
  ).toContainText("Lower is worse");
  await page.screenshot({ path: `${evidence}/drilldown-desktop.png`, fullPage: true });

  // Every indicator explains itself: its name opens "About this data" with
  // the definition, this area's value, how it counts, and its source.
  await density
    .getByRole("button", { name: "About this data: Population density" })
    .click();
  const explainer = page.getByTestId("indicator-explainer");
  await expect(page.getByRole("dialog")).toContainText("About this data · Exposure");
  await expect(explainer).toContainText("What it measures");
  await expect(explainer).toContainText("Population density (test catalogue)");
  await expect(explainer).toContainText("How it counts in the score");
  await expect(explainer).toContainText("Higher is worse");
  await expect(
    explainer.getByRole("link", { name: "Census of India 2011" }),
  ).toHaveAttribute("href", "https://example.org/test-source.csv");
  await expect(explainer.getByText("Higher is worse")).toHaveCSS("height", "28px");
  await page.screenshot({ path: `${evidence}/explainer-desktop.png` });
  await page.keyboard.press("Escape");
  await expect(explainer).toHaveCount(0);
  // A missing value says it is missing, why it is not scored, and what fills it.
  await utci
    .getByRole("button", {
      name: "About this data: Mean daily maximum heat index on heat-stress days",
    })
    .click();
  await expect(page.getByTestId("indicator-explainer")).toContainText("No value yet");
  await expect(page.getByTestId("indicator-explainer")).toContainText(
    "left out of the score rather than counted as zero",
  );
  await page.keyboard.press("Escape");

  // Back on the map, another division opens from the map; the panel follows.
  await page.getByRole("button", { name: "← Back to the map" }).click();
  await page.waitForURL(/\?area=geo-in-madhya-pradesh-division-[a-z]+$/);
  await page.getByRole("button", { name: /^Rewa Division: / }).click();
  await page.waitForURL(/area=geo-in-madhya-pradesh-division-rewa$/);
  await expect(
    areaPanel(page, "Rewa Division").getByRole("heading", {
      level: 2,
      name: "Rewa Division",
    }),
  ).toBeVisible();

  // The unscored division opens too, and says why.
  await page.getByRole("button", { name: "← Ranking" }).click();
  await page.waitForURL(new RegExp(`/vulnerability/${MP}$`));
  await rows.last().getByRole("button").click();
  await expect(areaPanel(page, "Shahdol Division")).toContainText(
    "Insufficient data: a component has no indicator data for this area",
  );
  await page.getByRole("button", { name: "← Ranking" }).click();
  await page.waitForURL(new RegExp(`/vulnerability/${MP}$`));
  await expect(page.getByText("Area detail", { exact: true })).toHaveCount(0);

  // Search narrows the list, and says when nothing matches.
  const search = page.getByRole("searchbox", { name: "Search divisions" });
  await expect(search).toHaveAttribute("placeholder", "Search 10 divisions");
  await search.fill("rew");
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText("Rewa Division");
  await search.fill("zzz");
  await expect(rows.first()).toHaveText("No divisions match “zzz”.");
  await search.fill("");
  await expect(rows).toHaveCount(10);

  // Without a published heat-health model the page shows vulnerability alone.
  await expect(page.getByText(/attributable to heat/)).toHaveCount(0);

  // A planner is offered nothing administrative.
  await expect(page.getByRole("link", { name: /Settings → VRA/ })).toHaveCount(0);
  expect(api.requests.filter((r) => /coverage|template|values|runs/.test(r))).toEqual(
    [],
  );
  // (The Learning hub we started from reads its own catalogue, not faked here.)
  expect(api.unhandled.filter((r) => !r.includes("/learning/"))).toEqual([]);
});

test("vulnerability connects to the heat-health model: impact, priority and the area's estimate", async ({
  page,
}) => {
  const api = await installVra(page, { ...planner, assessed: ["mp"] });
  const divisions = frames.madhyaPradesh.areas;
  // The model's attributable share of low birth weight, one value per division.
  const share = new Map(
    divisions.map((area, index) => [area.geography_id, 2 + index * 0.7]),
  );
  api.on(/^\/api\/chart\/heat-outlook\/[^/]+\/map$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        geography_id: frames.madhyaPradesh.id,
        outcome: "lbw",
        month: null,
        metric: "attributable_fraction",
        unit: "percent",
        bounds: frames.madhyaPradesh.bounds,
        simplify_tolerance_degrees: 0.01,
        areas: divisions.map((area) => ({
          ...area,
          value_percent: share.get(area.geography_id),
          missing_reason: null,
          odds_ratio: 1.1,
          on_training_support: true,
        })),
      }),
    }),
  );
  await page.goto(`/vulnerability/${MP}`);
  const tabs = page.getByRole("tablist", { name: "View" });
  await expect(tabs.getByRole("tab", { name: "Risk" })).toHaveAttribute(
    "aria-selected",
    "true",
  );

  // Hazard: the same map, coloured by the hazard component's five groups.
  await tabs.getByRole("tab", { name: "Hazard" }).click();
  await expect(
    page.getByRole("heading", { level: 2, name: "Climate hazard", exact: true }),
  ).toBeVisible();
  await expect(page.locator("svg path[data-interactive]")).toHaveCount(10);
  await expect(
    page.getByRole("button", {
      name: /^Bhopal Division: (Very high|High|Moderate|Low|Very low) · hazard \d\.\d\d · rank \d of 10$/,
    }),
  ).toBeVisible();
  await expect(page.getByRole("region", { name: "Most hazard first" })).toBeVisible();
  await page.screenshot({ path: `${evidence}/hazard-desktop.png`, fullPage: true });

  // Adaptive capacity reads the other way: least able to cope first, darkest.
  await tabs.getByRole("tab", { name: "Adaptive capacity" }).click();
  const legend = page.getByRole("group", {
    name: "Adaptive capacity: highlight a class",
  });
  for (const label of ["Least able", "Less able", "Middle", "More able", "Most able"])
    await expect(
      legend.getByRole("button", { name: label, exact: true }),
    ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Least able to cope first" }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("list", { name: "Divisions by capacity" })
      .getByRole("listitem")
      .first(),
  ).toContainText("Least able");
  await page.screenshot({ path: `${evidence}/capacity-desktop.png`, fullPage: true });
  await tabs.getByRole("tab", { name: "Risk" }).click();

  // An opened area carries the model's estimate next to its vulnerability.
  const rows = ranking(page).getByRole("listitem");
  await rows.first().getByRole("button").click();
  await expect(areaPanel(page, /Division$/)).toContainText(
    /\d+\.\d% of low birth weight here is attributable to heat/,
  );
  await areaPanel(page, /Division$/)
    .getByRole("button", { name: "Why, and what to do" })
    .click();
  await page.waitForURL(/&view=why$/);
  await page.getByRole("button", { name: "Every indicator" }).click();
  const model = detail(page).getByRole("region", { name: "Health impact (model)" });
  await expect(model).toContainText(
    /\d+\.\d% of low birth weight here is attributable to heat/,
  );
  await expect(model).toHaveCSS("background-color", "rgba(234, 115, 50, 0.12)");
  expect(
    api.requests.some((r) =>
      r.startsWith("GET /api/chart/heat-outlook/geo-in-madhya-pradesh/map"),
    ),
  ).toBe(true);
  expect(api.unhandled.filter((r) => !r.includes("/learning/"))).toEqual([]);
});

test("why an area scores as it does, and what to do: the formula, each component opened, the repository's actions", async ({
  page,
}) => {
  const api = await installVra(page, { ...planner, assessed: ["mp"] });
  await page.goto(`/vulnerability/${MP}`);
  const rows = ranking(page).getByRole("listitem");
  await rows.first().getByRole("button").click();
  const opened = areaPanel(page, /Division$/);
  const why = opened.getByRole("button", { name: "Why, and what to do" });
  await expect(why).toHaveCSS("height", "40px");
  await why.click();
  await page.waitForURL(/\?area=geo-in-madhya-pradesh-division-[a-z]+&view=why$/);

  // The formula as live tiles, every score relative to the other areas.
  await expect(
    page.getByRole("heading", {
      level: 2,
      name: /^\w+ Division · why it ranks 1st of 9$/,
    }),
  ).toBeVisible();
  await expect(page.getByText(/Four components multiply into one/)).toHaveCount(0);
  const formula = page.getByRole("list", { name: "How the risk score is made" });
  await expect(formula.getByRole("listitem")).toHaveCount(5);
  await expect(formula.getByRole("listitem")).toContainText([
    "Hazard",
    "Exposure",
    "Sensitivity",
    "Adaptive capacity",
    "Climate risk to health",
  ]);
  await expect(formula.getByRole("listitem").last()).toContainText("Very high");

  // Hazard opens first: full indicator names with units, bars, the actions.
  const hazard = page.getByRole("button", { name: /^Hazard/, expanded: true });
  await expect(hazard).toContainText(
    // Hazard has a value for all ten divisions, so it ranks ten even though
    // one (Shahdol, no exposure data) has no overall score.
    /\d+(st|nd|rd|th) of 10 for hazard\. Driven by /,
  );
  const hazardRows = page
    .getByRole("list", { name: /indicators$/ })
    .getByRole("listitem");
  await expect(hazardRows.first()).toContainText(/days\/yr|°C|number of events|mm/);
  await expect(hazardRows.first().getByRole("img")).toHaveAccessibleName(
    /more (raises|lowers) risk$/,
  );
  await expect(
    page.getByRole("heading", { level: 4, name: "Prepare for the hazards" }),
  ).toBeVisible();
  const actions = page
    .getByRole("list", { name: "Prepare for the hazards" })
    .getByRole("listitem");
  await expect(actions.first()).toBeVisible();
  // An action opens to say why, and links into the repository.
  await actions.first().getByRole("button").click();
  await expect(
    actions.first().getByRole("link", { name: "Open in the repository" }),
  ).toHaveAttribute("href", /\/dashboard\/geo-in-madhya-pradesh\/actions\?action=/);
  await page.screenshot({ path: `${evidence}/why-desktop.png`, fullPage: true });

  // Another component opens in its place; the first closes.
  await page.getByRole("button", { name: /^Exposure/ }).click();
  await expect(
    page.getByRole("button", { name: /^Exposure/, expanded: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: /^Hazard/, expanded: false }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { level: 4, name: "Reduce exposure" }),
  ).toBeVisible();

  // Back keeps the area selected on the map page.
  await page.getByRole("button", { name: "← Back to the map" }).click();
  await page.waitForURL(/\?area=geo-in-madhya-pradesh-division-[a-z]+$/);
  await expect(areaPanel(page, /Division$/)).toBeVisible();
  expect(api.unhandled.filter((r) => !r.includes("/learning/"))).toEqual([]);
});

test("the table shows every area against every indicator, like the assessment workbook", async ({
  page,
}) => {
  const api = await installVra(page, { ...planner, assessed: ["mp"] });
  await page.goto(`/vulnerability/${MP}`);
  await page.getByRole("button", { name: "Table view" }).click();

  const table = page.getByRole("region", { name: "Assessment table" });
  const sheet = table.getByRole("table");
  // Composite: one row per division, ranked, with class and component scores.
  await expect(sheet.locator("tbody tr")).toHaveCount(10);
  await expect(sheet.locator("tbody tr").first().locator("td").first()).toHaveText("1");
  for (const heading of [
    "Risk score",
    "Hazard",
    "Exposure",
    "Sensitivity",
    "Adaptive capacity",
    "Vulnerability",
  ])
    await expect(
      sheet.getByRole("columnheader", { name: new RegExp(heading) }).first(),
    ).toBeVisible();
  // Shahdol has no exposure values: its scores are dashes, never zero.
  const shahdol = sheet.locator("tbody tr").filter({ hasText: "Shahdol Division" });
  await expect(shahdol).toContainText("Not scored");
  await expect(shahdol.getByTitle("No value").first()).toBeVisible();
  await page.screenshot({ path: `${evidence}/table-composite.png`, fullPage: true });

  // Hazard: each category is one group, and an indicator no area holds is
  // hidden until asked for.
  await table.getByRole("tab", { name: "Hazard" }).click();
  const empty = sheet.getByRole("columnheader", {
    name: /Mean daily maximum heat index/,
  });
  await expect(empty).toHaveCount(0);
  await table.getByRole("button", { name: "Show 1 indicator without data" }).click();
  await expect(empty).toHaveCount(1);
  await expect(empty).toContainText("Not scored: no data");
  // A column no area holds is greyed, never shown as data.
  await expect(empty).toHaveAttribute("data-unknown", "true");
  await expect(empty).toHaveCSS("background-color", "rgb(236, 234, 231)");
  const groupLabels = (
    await sheet.locator("thead tr").first().locator("th").allTextContents()
  )
    .map((label) => label.trim())
    .filter(Boolean);
  expect(groupLabels).toEqual(["Extreme heat", "Flood", "Component"]);
  await table.getByRole("button", { name: "Hide indicators without data" }).click();
  await expect(empty).toHaveCount(0);

  // A component sheet: raw values in each indicator's unit, then 0-1 scores.
  await table.getByRole("tab", { name: "Exposure" }).click();
  await expect(
    sheet.getByRole("columnheader", { name: /Exposure score/ }),
  ).toBeVisible();
  const firstValue = sheet.locator("tbody tr").first().locator("td").nth(1);
  await expect(firstValue).toHaveText(/^[\d,.]+$/);
  await table.getByRole("tab", { name: "Scores 0–1" }).click();
  await expect(table.getByRole("tab", { name: "Scores 0–1" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(table.getByRole("tab", { name: "Exposure" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(table.getByRole("tab", { name: "Values" })).toHaveAttribute(
    "aria-selected",
    "false",
  );
  await expect(firstValue).toHaveText(/^(0|1)\.\d{2}$/);
  await page.screenshot({
    path: `${evidence}/table-exposure-scores.png`,
    fullPage: true,
  });

  // Sorting by a column and selecting an area name opens its drill-down.
  await table.getByRole("tab", { name: "Composite" }).click();
  const riskHeader = sheet.getByRole("columnheader", { name: /Risk score/ });
  await riskHeader.getByRole("button").click();
  await expect(riskHeader).toHaveAttribute("aria-sort", "descending");
  await sheet.getByRole("button", { name: "Rewa Division", exact: true }).click();
  await expect(
    detail(page).getByRole("heading", { level: 2, name: "Rewa Division" }),
  ).toBeVisible();

  // Download: the composite sheet as CSV, one row per division.
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    table.getByRole("button", { name: "Download CSV" }).click(),
  ]);
  const csv = await readFile(await download.path(), "utf8");
  const lines = csv.trim().split("\n");
  expect(lines[0]).toContain("Risk score (0–100)");
  expect(lines).toHaveLength(11);

  // Design system: the download is a small secondary button, headers in Fira Sans.
  const button = table.getByRole("button", { name: "Download CSV" });
  expect(await button.evaluate((el) => getComputedStyle(el).height)).toBe("32px");
  expect(await riskHeader.evaluate((el) => getComputedStyle(el).fontFamily)).toMatch(
    /Fira Sans/,
  );
  expect(api.requests.some((url) => url.includes(`/vra/${MP}/matrix`))).toBe(true);
});

test("before any run the page says so, and sends an admin to Settings", async ({
  page,
}) => {
  const api = await installVra(page);
  await page.goto(`/vulnerability/${MP}`);
  await expect(
    page.getByRole("heading", { name: "Madhya Pradesh has not been assessed yet" }),
  ).toBeVisible();
  await expect(page.locator("svg path[data-interactive]")).toHaveCount(0);
  await expect(ranking(page)).toHaveCount(0);
  await page.screenshot({ path: `${evidence}/empty-admin.png`, fullPage: true });
  expect(api.requests.some((r) => r.includes("/vra/geo-in-madhya-pradesh/map"))).toBe(
    false,
  );

  await page
    .getByRole("link", { name: "Load indicators and run it in Settings → VRA" })
    .click();
  await page.waitForURL(/\/settings\?tab=vra&vra_frame=geo-in-madhya-pradesh$/);
  await expect(card(page)).toBeVisible();
  await expect(
    card(page).getByRole("combobox", { name: "Place to assess" }),
  ).toHaveText(/Madhya Pradesh · 10 divisions/);
  expect(api.unhandled).toEqual([]);
});

test("a planner sees the empty state without an admin link", async ({ page }) => {
  await installVra(page, planner);
  await page.goto(`/vulnerability/${MP}`);
  await expect(
    page.getByText(
      "An administrator runs it from Settings once indicator data is loaded.",
    ),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: /Settings → VRA/ })).toHaveCount(0);
  await page.screenshot({ path: `${evidence}/empty-planner.png`, fullPage: true });
});

test("an admin uploads values, sees each rejected row, runs, and the page shows it", async ({
  page,
}) => {
  const api = await installVra(page);
  await page.goto(`/settings?tab=vra&vra_frame=${MP}`);
  const indicators = card(page);
  await expect(
    indicators.getByRole("combobox", { name: "Place to assess" }),
  ).toHaveText(/Madhya Pradesh/);
  // Nothing held yet.
  await indicators.getByRole("button", { name: /^Exposure/ }).click();
  await expect(
    indicators.getByRole("row", { name: "Population density" }),
  ).toContainText("No data");
  await expect(
    indicators.getByText("Nothing uploaded for this place yet."),
  ).toBeVisible();

  // The template: one row per division and uploadable indicator, values blank.
  await indicators.getByRole("button", { name: "Upload CSV", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Upload indicator values" });
  await expect(dialog.getByRole("combobox", { name: "Template" })).toBeFocused();
  const download = page.waitForEvent("download");
  await dialog.getByRole("button", { name: "Download template" }).click();
  const file = await download;
  expect(file.suggestedFilename()).toBe(`vra-template-${MP}.csv`);
  const template = (await readFile((await file.path()) as string, "utf8"))
    .trim()
    .split("\n");
  expect(template[0]).toBe(
    "area_code,area_name,indicator_code,value,vintage,source_name,source_url,notes",
  );
  expect(template).toContain("bhopal,Bhopal Division,exp.population_density,,,,,");
  expect(template.some((line) => line.includes("haz.heatwave_days_12m"))).toBe(false);

  // A filled file with four bad rows: unknown area, a retired indicator, a
  // value that is not a number, a missing vintage.
  const csv = filledTemplate([
    "atlantis,Atlantis,exp.population_density,410,2011,Census,,",
    "bhopal,Bhopal Division,haz.heatwave_days_12m,12,2025,,,",
    "rewa,Rewa Division,sens.slum_population_share,n/a,2011,,,",
    "sagar,Sagar Division,sens.slum_population_share,6.1,,,,",
  ]);
  const accepted = csv.trim().split("\n").length - 1 - 4;
  await dialog.getByLabel("CSV file", { exact: true }).setInputFiles({
    name: "mp-indicators.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(csv),
  });
  expect(api.uploads).toHaveLength(0);
  await dialog.getByRole("button", { name: "Validate and upload" }).click();
  const result = dialog.getByRole("status").filter({ hasText: "mp-indicators.csv" });
  await expect(result).toContainText(
    `mp-indicators.csv: ${accepted} rows accepted, 4 rejected.`,
  );
  const rejected = result.getByRole("list", { name: "Rejected rows" });
  await expect(rejected.getByRole("listitem")).toHaveText([
    /Row \d+area_code "atlantis" is not a division of Madhya Pradesh/,
    /Row \d+indicator_code "haz.heatwave_days_12m" cannot be uploaded \(dropped\)/,
    /Row \d+value "n\/a" is not a number/,
    /Row \d+vintage is required/,
  ]);
  // The file went to the API as CSV text, named.
  expect(api.uploads).toHaveLength(1);
  expect(api.uploads[0]).toMatchObject({
    frame: MP,
    fileName: "mp-indicators.csv",
    contentType: "text/csv",
  });
  expect(api.uploads[0].body).toBe(csv);
  await expect(dialog.getByLabel("CSV file", { exact: true })).toHaveValue("");
  await page.screenshot({ path: `${evidence}/upload-partial.png`, fullPage: true });
  await dialog.getByRole("button", { name: "Close", exact: true }).click();

  // Coverage is read again: nine of ten divisions have exposure values.
  await expect(
    indicators.getByRole("row", { name: "Population density" }),
  ).toContainText("9 of 10");
  await expect(
    indicators.getByRole("row", { name: "Population density" }),
  ).toContainText("2011");
  const recent = indicators.getByRole("listitem", {
    name: "mp-indicators.csv, Completed",
  });
  await expect(recent).toContainText(`${accepted} accepted · 4 rejected`);

  // A file with no usable row is refused whole.
  await indicators.getByRole("button", { name: "Upload CSV", exact: true }).click();
  await dialog.getByLabel("CSV file", { exact: true }).setInputFiles({
    name: "wrong.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      "area_code,area_name,indicator_code,value,vintage,source_name,source_url,notes\natlantis,,exp.population_density,1,2011,,,\n",
    ),
  });
  await dialog.getByRole("button", { name: "Validate and upload" }).click();
  await expect(dialog.getByRole("alert")).toContainText(
    "wrong.csv was not loaded: no row could be used.",
  );
  await dialog.getByRole("button", { name: "Close", exact: true }).click();
  await expect(
    indicators.getByRole("listitem", { name: "wrong.csv, Failed" }),
  ).toBeVisible();
  await expect(
    indicators.getByRole("row", { name: "Population density" }),
  ).toContainText("9 of 10");

  // Run: nine divisions scored; the link opens the page with the result.
  await indicators.getByRole("button", { name: "Run assessment" }).click();
  await expect(
    indicators.getByRole("status").filter({ hasText: "Assessment run" }),
  ).toContainText("Assessment run: 9 of 10 divisions scored");
  expect(api.runs).toEqual([MP]);
  await indicators.getByRole("button", { name: /^Hazard/ }).click();
  await expect(
    indicators.getByRole("row", {
      name: "Change in extreme hot days, 2015–2024 vs 1982–2011",
    }),
  ).toContainText("10 of 10");
  await page.screenshot({ path: `${evidence}/run-done.png`, fullPage: true });

  await indicators
    .getByRole("link", { name: "Open the vulnerability map for Madhya Pradesh" })
    .click();
  await page.waitForURL(new RegExp(`/vulnerability/${MP}$`));
  await expect(ranking(page).getByRole("listitem")).toHaveCount(10);
  await expect(page.locator("svg path[data-interactive]")).toHaveCount(10);
  expect(api.unhandled).toEqual([]);
});

test("a planner has no indicators card and the admin endpoints refuse them", async ({
  page,
}) => {
  const api = await installVra(page, { ...planner, assessed: ["mp"] });
  await page.goto(`/settings?tab=vra&vra_frame=${MP}`);
  await expect(page).toHaveURL(/\/settings$/);
  await expect(page.getByText("Planning location")).toBeVisible();
  await expect(card(page)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Run assessment" })).toHaveCount(0);
  expect(api.requests.filter((r) => r.includes("/api/chart/vra/"))).toEqual([]);

  // Asked directly from the signed-in page, the admin endpoints say no.
  const statuses = await page.evaluate(async (frame) => {
    const calls = [
      fetch(`/api/chart/vra/${frame}/coverage`),
      fetch(`/api/chart/vra/${frame}/template.csv`),
      fetch(`/api/chart/vra/${frame}/values?file_name=x.csv`, {
        method: "POST",
        headers: { "content-type": "text/csv" },
        body: "area_code\n",
      }),
      fetch(`/api/chart/vra/${frame}/runs`, { method: "POST" }),
    ];
    return Promise.all(calls.map(async (call) => (await call).status));
  }, MP);
  expect(statuses).toEqual([403, 403, 403, 403]);
});

test("switching country moves the frame: Kenya ranks Kenya's counties", async ({
  page,
}) => {
  const api = await installVra(page, { assessed: ["mp", "ke"] });
  await page.goto(`/vulnerability/${MP}`);
  await expect(ranking(page)).toContainText("Bhopal Division");

  await choose(page, "Country", "Kenya");
  // Kenya opens with Mombasa, its demo city, selected.
  await page.waitForURL(/\/vulnerability\/geo-ke\?area=geo-ke-mombasa$/);
  await expect(
    page.getByRole("heading", {
      level: 1,
      name: "Vulnerability and resilience · Kenya",
    }),
  ).toBeVisible();
  // Mombasa opens in the ranking's place; back to the ranking for the counts.
  await expect(areaPanel(page, "Mombasa")).toBeVisible();
  await page.getByRole("button", { name: "← Ranking" }).click();
  await expect(ranking(page).getByRole("listitem")).toHaveCount(47);
  await expect(ranking(page)).toContainText("Baringo");
  await expect(ranking(page)).not.toContainText("Division");
  await expect(page.locator("svg path[data-interactive]")).toHaveCount(47);
  expect(api.requests).toContain("GET /api/chart/vra/geo-ke/assessment");

  // A county from the picker opens it within Kenya.
  await choose(page, "County", "Kajiado");
  await page.waitForURL(/\/vulnerability\/geo-ke\?area=geo-ke-kajiado$/);
  await expect(
    areaPanel(page, "Kajiado").getByRole("heading", { level: 2, name: "Kajiado" }),
  ).toBeVisible();
  await page.screenshot({ path: `${evidence}/kenya-desktop.png`, fullPage: true });

  // A leaf in the URL opens its parent frame with itself selected.
  await page.goto("/vulnerability/geo-in-madhya-pradesh-division-indore");
  await page.waitForURL(
    /\/vulnerability\/geo-in-madhya-pradesh\?area=geo-in-madhya-pradesh-division-indore$/,
  );
  await expect(
    areaPanel(page, "Indore Division").getByRole("heading", {
      level: 2,
      name: "Indore Division",
    }),
  ).toBeVisible();
  expect(api.unhandled).toEqual([]);
});

test("Kenya opens on Mombasa, the map zooms to it, and its constituencies open as their own ranking", async ({
  page,
}) => {
  const api = await installVra(page, { assessed: ["mp", "ke", "mombasa"] });
  await page.goto(`/vulnerability/${MP}`);
  await expect(ranking(page)).toContainText("Bhopal Division");

  // Arriving in Kenya opens Mombasa, its demo city, already selected.
  await choose(page, "Country", "Kenya");
  await page.waitForURL(/\/vulnerability\/geo-ke\?area=geo-ke-mombasa$/);
  const panel = areaPanel(page, "Mombasa");
  await expect(panel.getByRole("heading", { level: 2, name: "Mombasa" })).toBeVisible();

  // The map zooms in on small Mombasa; "Zoom out" returns to all of Kenya.
  const zoom = page.getByTestId("map-zoom");
  await expect(zoom).toHaveCSS("transform", /^matrix\((?!1, 0, 0, 1, 0, 0\))/);
  await page.screenshot({ path: `${evidence}/mombasa-zoomed.png`, fullPage: true });
  await page.getByRole("button", { name: "Zoom out" }).click();
  await expect(zoom).toHaveCSS("transform", "none");
  await expect(page.getByRole("button", { name: "Zoom out" })).toHaveCount(0);

  // Closing the area stays on Kenya: the preferred area is not forced back.
  await panel.getByRole("button", { name: "← Ranking" }).click();
  await page.waitForURL(/\/vulnerability\/geo-ke$/);
  await expect(areaPanel(page, "Mombasa")).toHaveCount(0);

  // Mombasa's six constituencies open as their own assessment.
  await ranking(page)
    .getByRole("button", { name: /Mombasa,/ })
    .click();
  await page.waitForURL(/area=geo-ke-mombasa$/);
  const inside = areaPanel(page, "Mombasa").getByRole("button", {
    name: "See Mombasa's 6 constituencies",
  });
  await expect(inside).toHaveCSS("height", "40px");
  await inside.click();
  await page.waitForURL(/\/vulnerability\/geo-ke-mombasa$/);
  await expect(ranking(page).getByRole("listitem")).toHaveCount(6);
  await expect(ranking(page)).toContainText("Likoni");
  await expect(page.locator("svg path[data-interactive]")).toHaveCount(6);
  await page.screenshot({
    path: `${evidence}/mombasa-constituencies.png`,
    fullPage: true,
  });
  expect(api.requests).toContain("GET /api/chart/vra/geo-ke-mombasa/assessment");
  expect(api.unhandled).toEqual([]);
});

test("a frame outside the planner's area is refused, not shown", async ({ page }) => {
  await installVra(page, { ...planner, assessed: ["mp", "ke"] });
  await page.goto("/vulnerability/geo-ke");
  await expect(
    page.getByRole("alert").filter({ hasText: "outside your planning area" }),
  ).toHaveText("This place is outside your planning area.Try again");
  await expect(ranking(page)).toHaveCount(0);
  await expect(page.getByText("Baringo")).toHaveCount(0);
  // Only India is offered: there is no country to switch to.
  await expect(page.getByRole("combobox", { name: "Country" })).toHaveCount(0);
});

test("the page and the indicators card fit a phone without sideways scrolling", async ({
  page,
}) => {
  await installVra(page, { assessed: ["mp"] });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/vulnerability/${MP}`);
  await expect(ranking(page).getByRole("listitem")).toHaveCount(10);
  await noSidewaysScroll(page);
  await page.screenshot({ path: `${evidence}/page-phone.png`, fullPage: true });

  await ranking(page).getByRole("listitem").first().getByRole("button").click();
  await expect(areaPanel(page, /Division$/)).toBeVisible();
  await noSidewaysScroll(page);
  await areaPanel(page, /Division$/)
    .getByRole("button", { name: "Why, and what to do" })
    .click();
  await page.waitForURL(/&view=why$/);
  await noSidewaysScroll(page);
  await page.getByRole("button", { name: "Every indicator" }).click();
  await expect(
    detail(page).getByRole("group", { name: /^Indicators for / }),
  ).toBeVisible();
  await expect(detail(page)).toBeInViewport();
  await noSidewaysScroll(page);
  await page.screenshot({ path: `${evidence}/drilldown-phone.png`, fullPage: true });

  await page.goto(`/settings?tab=vra&vra_frame=${MP}`);
  await card(page)
    .getByRole("button", { name: /^Sensitivity/ })
    .click();
  await expect(card(page).getByRole("row", { name: "Slum population" })).toBeVisible();
  await noSidewaysScroll(page);
  await page.screenshot({ path: `${evidence}/settings-phone.png`, fullPage: true });
  await card(page).getByRole("button", { name: "Upload CSV", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Upload indicator values" });
  await expect(dialog.getByRole("combobox", { name: "Template" })).toBeFocused();
  await expect(dialog.getByRole("table", { name: "Template fields" })).toBeVisible();
  await noSidewaysScroll(page);
  expect(
    await dialog.evaluate((element) => element.scrollWidth - element.clientWidth),
  ).toBeLessThanOrEqual(0);
  await page.screenshot({ path: `${evidence}/upload-phone.png`, fullPage: true });
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(
    card(page).getByRole("button", { name: "Upload CSV", exact: true }),
  ).toBeFocused();
});

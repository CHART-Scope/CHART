import { expect, test, type Page, type Route } from "@playwright/test";

import { installFakeApi, json, mapFor } from "./support/fakeApi";
import { actionList, FEED_FILES } from "./support/actions";

const actionsUrl =
  "/dashboard/geo-in-mp/actions?outcome=lbw&admin_unit=geo-in-mp-bhopal";

async function choose(page: Page, label: string, option: string) {
  await page
    .getByRole("group", { name: "Filter actions" })
    .getByRole("combobox", { name: label, exact: true })
    .click();
  await page.getByRole("option", { name: option, exact: true }).click();
}

const cards = (page: Page) =>
  page.getByRole("list", { name: /actions$/ }).getByRole("button");
const panel = (page: Page) => page.getByRole("dialog");

test("see all opens the action repository for the same place and outcome", async ({
  page,
}) => {
  await installFakeApi(page);
  await page.goto("/dashboard/geo-in-mp?admin_unit=geo-in-mp-bhopal&outcome=lbw");

  const panel = page.getByRole("region", { name: "Recommended actions" });
  // The call to action is the secondary button: nexus blue text and border
  // on white; no hazard chip.
  const seeAll = panel.getByRole("link", { name: "See all recommended actions" });
  await expect(seeAll).toHaveCSS("background-color", "rgb(255, 255, 255)");
  await expect(seeAll).toHaveCSS("color", "rgb(56, 62, 233)");
  await expect(seeAll).toHaveCSS("border-top-color", "rgb(56, 62, 233)");
  await expect(seeAll).toHaveCSS("height", "40px");
  await expect(seeAll).toHaveCSS("font-family", /Fira Sans/);
  await expect(panel.getByText(/^For extreme heat$/i)).toHaveCount(0);
  await seeAll.click();
  await page.waitForURL(/\/dashboard\/geo-in-mp\/actions\?/);
  const url = new URL(page.url());
  expect(url.searchParams.get("admin_unit")).toBe("geo-in-mp-bhopal");
  expect(url.searchParams.get("outcome")).toBe("lbw");
  await expect(
    page.getByRole("heading", { name: "Recommended actions" }),
  ).toBeVisible();
  // The list view opens on every timeframe.
  await expect(page.getByRole("button", { name: "List", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByRole("list", { name: "All actions" })).toBeVisible();
  await expect(cards(page)).toHaveCount(4);
});

test("the timeframe and other filters narrow the list", async ({ page }) => {
  await installFakeApi(page);
  await page.goto(actionsUrl);

  await choose(page, "Timeframe", "During heat season");
  await expect(page).toHaveURL(/season=during/);
  await expect(
    page.getByRole("list", { name: "During heat season actions" }),
  ).toBeVisible();
  await expect(cards(page)).toHaveCount(3);

  await choose(page, "Department", "Labour and occupational safety");
  await expect(cards(page)).toHaveCount(1);
  await expect(cards(page).first()).toContainText("Safe heat protocols");

  await choose(page, "Cost level", "Low");
  await expect(page.getByRole("status")).toHaveText("No actions match these filters.");

  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(cards(page)).toHaveCount(4);
  await expect(page).not.toHaveURL(/season=/);

  await page.screenshot({
    path: "../outputs/e2e/web/action-repository.png",
    fullPage: true,
  });
});

test("the detail panel jumps between sections and walks the filtered list", async ({
  page,
}) => {
  await installFakeApi(page);
  await page.goto(actionsUrl);

  await cards(page).first().click();
  await expect(page).toHaveURL(/action=recCounsel/);
  await expect(panel(page).getByRole("heading", { level: 2 })).toHaveText(
    "Provide pregnancy-specific heat health counselling to pregnant women",
  );

  const sections = panel(page).getByRole("navigation", { name: "Action sections" });
  await sections.getByRole("button", { name: "Evidence" }).click();
  await expect(sections.getByRole("button", { name: "Evidence" })).toHaveAttribute(
    "aria-current",
    "true",
  );
  await expect(
    panel(page).getByRole("link", { name: /NRDC \(2024\)/ }),
  ).toBeInViewport();
  // A reference without a link is listed as plain text.
  await expect(panel(page).getByText("A citation without a link")).toBeVisible();
  await expect(panel(page).getByText("Case studies")).toBeVisible();

  // Curators' "1." lines render as a list.
  const steps = panel(page).getByRole("region", { name: "Steps" });
  await expect(steps.getByRole("listitem")).toHaveText([
    "Drink water often",
    "Rest in a shaded place",
  ]);
  await sections.getByRole("button", { name: "Stakeholders" }).click();
  await expect(panel(page).getByText("ASHA", { exact: true })).toBeVisible();

  // A reload keeps the panel open on the same action.
  await page.reload();
  await expect(panel(page).getByRole("heading", { level: 2 })).toContainText(
    "pregnancy-specific",
  );

  await panel(page).getByRole("button", { name: "Next action" }).click();
  await expect(panel(page).getByRole("heading", { level: 2 })).toContainText(
    "basic equipment and medicines",
  );
  await expect(page).toHaveURL(/action=recEquipment/);
  await panel(page).getByRole("button", { name: "Previous action" }).click();
  await expect(panel(page).getByRole("heading", { level: 2 })).toContainText(
    "pregnancy-specific",
  );

  await page.screenshot({ path: "../outputs/e2e/web/actions-panel.png" });

  await page.keyboard.press("Escape");
  await expect(page).not.toHaveURL(/action=/);
  await expect(panel(page)).toBeHidden();
});

test("status persists and shows on the cards and the dashboard", async ({ page }) => {
  await installFakeApi(page);
  await page.goto(`${actionsUrl}&action=recCounsel`);

  await panel(page).getByRole("combobox", { name: "Action status" }).click();
  await page.getByRole("option", { name: "In progress", exact: true }).click();
  await page.keyboard.press("Escape");

  const card = cards(page).first();
  await expect(card).toContainText("In progress");

  await choose(page, "Status", "Not started");
  await expect(cards(page)).toHaveCount(3);
  await expect(cards(page).first()).toContainText("basic equipment");

  // The same place's dashboard list reads the same record.
  await page.goto("/dashboard/geo-in-mp?admin_unit=geo-in-mp-bhopal&outcome=lbw");
  await expect(
    page.getByRole("button", { name: /Open Provide pregnancy-specific/ }).first(),
  ).toContainText("In progress");
});

test("actions that fail to load say so and can be retried", async ({ page }) => {
  const api = await installFakeApi(page);
  let calls = 0;
  api.on(/^\/api\/chart\/actions$/, (route) => {
    calls += 1;
    return calls === 1
      ? json(route, { error: "INTERNAL_ERROR" }, 500)
      : json(route, actionList);
  });
  await page.goto(actionsUrl);

  const alert = page.getByRole("main").getByRole("alert");
  await expect(alert).toContainText("Recommended actions could not be loaded.");
  await expect(cards(page)).toHaveCount(0);
  await alert.getByRole("button", { name: "Try again" }).click();
  await expect(alert).toBeHidden();
  await expect(cards(page)).toHaveCount(4);
});

/** The heat-season calendar in effect for Bhopal (Settings > Heat seasons):
 * twelve letters from January, b before, d during, a after, o off. */
const heatSeason = (
  months: string,
  inheritedFrom: string | null = "Madhya Pradesh",
) => ({
  geography_id: "geo-in-mp-bhopal",
  name: "Bhopal",
  level_label: "Division",
  parent_id: "geo-in-mp",
  depth: 2,
  own: inheritedFrom ? null : months,
  months,
  state: inheritedFrom ? "inherited" : "custom",
  inherited_from: inheritedFrom,
  source: "IMD",
});
const seasonRoute = /^\/api\/chart\/heat-seasons\/geo-in-mp-bhopal$/;

const ganttCards = (page: Page) =>
  page.getByRole("list", { name: "Actions on the planning cycle" }).getByRole("button");

test("the Gantt chart lays actions on the place's planning cycle", async ({
  page,
}, testInfo) => {
  await page.clock.setFixedTime(new Date("2026-11-09T10:00:00"));
  const api = await installFakeApi(page);
  // India's March–June season with four months of preparation.
  api.on(seasonRoute, (route) => json(route, heatSeason("bbddddaaaabb")));
  await page.goto(actionsUrl);
  await page.getByRole("button", { name: "Gantt chart", exact: true }).click();
  await expect(page).toHaveURL(/view=gantt/);
  const chart = page.getByRole("region", { name: "Gantt chart" });
  await expect(
    chart.getByRole("list", { name: "Months" }).getByRole("listitem"),
  ).toHaveText([
    "Nov 2026",
    "Dec",
    "Jan 2027",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
  ]);
  await expect(chart.getByTestId("gantt-today")).toHaveText("9 Nov 2026");
  // The phases come from the place's calendar, editable in Settings.
  await expect(chart).toContainText(
    "4 months before the heat season, the heat season (March–June), and 4 months after.",
  );
  await expect(chart).toContainText(
    "Phases follow the Madhya Pradesh heat-season calendar",
  );
  await expect(
    chart.getByRole("link", { name: "Edit in Settings › Heat seasons" }),
  ).toHaveAttribute("href", "/settings?tab=seasons");
  for (const phase of [
    "Before heat season",
    "During heat season",
    "After heat season",
  ]) {
    await expect(chart.getByText(phase, { exact: true })).toBeVisible();
  }
  // Each card spans its seasons, earliest first.
  await expect(ganttCards(page)).toHaveCount(4);
  const names = await ganttCards(page).evaluateAll((buttons) =>
    buttons.map((button) => button.getAttribute("aria-label")),
  );
  expect(names).toEqual([
    "Ensure basic equipment and medicines for the heat season, Nov to Feb",
    "Provide pregnancy-specific heat health counselling to pregnant women, Nov to Jun",
    "Set up cool shelters in markets, Mar to Jun",
    "Safe heat protocols for pregnant workers, Mar to Oct",
  ]);
  const rows = page.getByRole("list", { name: "Actions on the planning cycle" });
  const track = (await rows.boundingBox())!;
  const shelter = (await ganttCards(page).nth(2).boundingBox())!;
  // Mar–Jun is columns 5–8 of 12 (cards keep a 10px gutter each side).
  expect((shelter.x - track.x - 10) / track.width).toBeCloseTo(4 / 12, 1);
  expect((shelter.width + 20) / track.width).toBeCloseTo(4 / 12, 1);
  await page.screenshot({ path: testInfo.outputPath("gantt.png"), fullPage: true });
  await page.screenshot({
    path: "../outputs/e2e/web/actions-gantt.png",
    fullPage: true,
  });

  // Filters apply to the chart too.
  await choose(page, "Department", "Labour and occupational safety");
  await expect(ganttCards(page)).toHaveCount(1);
  await page.getByRole("button", { name: "Clear filters" }).click();

  // A card opens the detail panel, and a reload keeps the chart and panel.
  await ganttCards(page).nth(2).click();
  await expect(page).toHaveURL(/action=/);
  await expect(panel(page).getByRole("heading", { level: 2 })).toHaveText(
    "Set up cool shelters in markets",
  );
  await page.reload();
  await expect(panel(page)).toBeVisible();
  await expect(chart).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "List", exact: true }).click();
  await expect(page).not.toHaveURL(/view=/);
  await expect(cards(page)).toHaveCount(4);
  expect(api.unhandled).toEqual([]);
});

for (const [label, respond, first, shelterSpan] of [
  [
    "a season that wraps the year",
    (route: Route) => json(route, heatSeason("dddaaaaabbbb", null)),
    "Sep 2026",
    "Jan to Mar",
  ],
  [
    "a calendar that cannot load",
    (route: Route) => json(route, { error: "UPSTREAM_UNAVAILABLE" }, 503),
    "Nov 2026",
    "Mar to Jun",
  ],
] as const) {
  test(`the Gantt chart handles ${label}`, async ({ page }) => {
    await page.clock.setFixedTime(new Date("2026-11-09T10:00:00"));
    const api = await installFakeApi(page);
    api.on(seasonRoute, respond);
    await page.goto(`${actionsUrl}&view=gantt`);
    const months = page
      .getByRole("region", { name: "Gantt chart" })
      .getByRole("list", { name: "Months" })
      .getByRole("listitem");
    await expect(months.first()).toHaveText(first);
    await expect(
      ganttCards(page).filter({ hasText: "Set up cool shelters in markets" }),
    ).toHaveAttribute("aria-label", `Set up cool shelters in markets, ${shelterSpan}`);
    expect(api.unhandled).toEqual([]);
  });
}

test("the dashboard groups recommended actions by heat season", async ({ page }) => {
  await installFakeApi(page);
  await page.goto("/dashboard/geo-in-mp?admin_unit=geo-in-mp-bhopal&outcome=lbw");
  const panel = page.getByRole("region", { name: "Recommended actions" });
  for (const [season, titles] of [
    [
      "Before heat season",
      [
        "Provide pregnancy-specific heat health counselling to pregnant women",
        "Ensure basic equipment and medicines for the heat season",
      ],
    ],
    [
      "During heat season",
      [
        "Provide pregnancy-specific heat health counselling to pregnant women",
        "Safe heat protocols for pregnant workers",
        "Set up cool shelters in markets",
      ],
    ],
    ["After heat season", ["Safe heat protocols for pregnant workers"]],
  ] as const) {
    const column = panel.getByRole("region", { name: season });
    await expect(column.getByRole("heading", { level: 3 })).toHaveText(season);
    await expect(column.getByRole("button")).toHaveText(
      titles.map((title) => new RegExp(title)),
    );
  }
  await panel
    .getByRole("region", { name: "After heat season" })
    .getByRole("button")
    .click();
  await expect(page.getByRole("dialog").getByRole("heading", { level: 2 })).toHaveText(
    "Safe heat protocols for pregnant workers",
  );
  await page.keyboard.press("Escape");
  await panel.screenshot({
    path: "../outputs/e2e/web/dashboard-actions-by-season.png",
  });
});

test("each action names the place's areas at elevated risk, highest first", async ({
  page,
}) => {
  await page.clock.setFixedTime(new Date("2026-11-09T10:00:00"));
  const api = await installFakeApi(page);
  api.on(seasonRoute, (route) => json(route, heatSeason("bbddddaaaabb")));
  // The state's divisions as the dashboard map shows them: no outlook map,
  // so the observed risk map is read.
  api.on(/^\/api\/chart\/risk\/geo-in-mp\/map$/, (route, url) => {
    const base = mapFor(url);
    const values: [string, number | null][] = [
      ["sagar", 9],
      ["rewa", 18],
      ["bhopal", 12],
      ["indore", 3],
      ["ujjain", 6],
      ["gwalior", null],
    ];
    return json(route, {
      ...base,
      areas: values.map(([code, value], index) => ({
        ...base.areas[0],
        geography_id: `geo-in-mp-${code}`,
        admin_unit_id: index + 1,
        code,
        name: `${code[0].toUpperCase()}${code.slice(1)} Division`,
        value_percent: value,
        missing_reason: value === null ? "no_prediction" : null,
      })),
    });
  });
  await page.goto(actionsUrl);

  // List (09a): no district dots, two names, the rest counted; 3% and the
  // division without a result are left out.
  const first = cards(page).first();
  await expect(first).toContainText("Rewa, Bhopal +2 more divisions at elevated risk");
  await expect(first.locator("[title]")).toHaveCount(0);
  await expect(first.locator('[class*="title"]').first()).toHaveCSS(
    "font-size",
    "14px",
  );
  // The breadcrumb's place leads back to its dashboard, as in the design.
  await expect(
    page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", {
      name: "Bhopal Division",
    }),
  ).toHaveAttribute(
    "href",
    "/dashboard/geo-in-mp?outcome=lbw&admin_unit=geo-in-mp-bhopal",
  );
  await expect(page.getByRole("link", { name: /Back to dashboard/ })).toHaveCount(0);
  await expect(cards(page)).toHaveCount(4);
  for (const card of await cards(page).all())
    await expect(card).toContainText("Rewa, Bhopal +2 more");

  // Gantt (09b): the same places under a "Priority divisions" heading.
  await page.getByRole("button", { name: "Gantt chart", exact: true }).click();
  const gantt = page
    .getByRole("list", { name: "Actions on the planning cycle" })
    .getByRole("button")
    .first();
  await expect(gantt.locator("[title]")).toHaveCount(0);
  await expect(gantt.locator('[class*="title"]').first()).toHaveCSS(
    "font-size",
    "14px",
  );
  await expect(gantt).toContainText("Priority divisions");
  await expect(gantt).toContainText("Rewa, Bhopal +2 more");
  await page.screenshot({
    path: "../outputs/e2e/web/actions-gantt-priority.png",
    fullPage: true,
  });
  expect(
    api.requests.some((request) => request.includes("/heat-outlook/geo-in-mp/map")),
  ).toBe(true);
  expect(api.unhandled).toEqual([]);
});

test("list cards show an emoji for the action type and the list keeps to 80% of the page", async ({
  page,
}) => {
  await installFakeApi(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(actionsUrl);
  const list = page.getByRole("list", { name: "All actions" });
  await expect(cards(page)).toHaveCount(4);

  const counselling = cards(page).filter({ hasText: "pregnancy-specific" });
  const thumb = counselling.locator("span[aria-hidden]").first();
  await expect(thumb).toHaveText("🗣️");
  await expect(thumb).toHaveCSS("font-size", "26px");
  await expect(
    cards(page)
      .filter({ hasText: "cool shelters" })
      .locator("span[aria-hidden]")
      .first(),
  ).toHaveText("🏗️");

  const widthRatio = () =>
    list.evaluate((el) => el.clientWidth / el.parentElement!.clientWidth);
  expect(await widthRatio()).toBeCloseTo(0.8, 2);

  // A phone uses the full width.
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(widthRatio).toBeCloseTo(1, 2);
});

/** Answers the feed's picture and PDF URLs with a 1×1 PNG and a tiny PDF. */
async function serveFeedFiles(page: Page) {
  const png = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
    "base64",
  );
  const pdf = Buffer.from(
    "%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n",
  );
  // The browser asks the API for the feed's files; the feed's own URLs are
  // never requested, since the bucket behind them is private.
  await page.route(`${FEED_FILES}/**`, (route: Route) => route.abort("failed"));
  await page.route("**/api/chart/actions/files/**", (route: Route) =>
    route.fulfill(
      route.request().url().endsWith(".pdf")
        ? { body: pdf, contentType: "application/pdf" }
        : { body: png, contentType: "image/png" },
    ),
  );
}

test("reference attachments open in a viewer, and a PDF downloads from there", async ({
  page,
}) => {
  await installFakeApi(page);
  await serveFeedFiles(page);
  await page.goto(`${actionsUrl}&action=recCounsel`);

  const evidence = panel(page).getByRole("region", { name: "Evidence" });
  await expect(evidence.getByText("Reference attachments")).toBeVisible();
  const tiles = evidence.getByRole("button", { name: /^Open / });
  await expect(tiles).toHaveCount(2);
  // A tile only opens: nothing downloads from the panel itself.
  await expect(evidence.getByRole("link", { name: /Download/ })).toHaveCount(0);
  await expect(tiles.nth(1).getByText("PDF", { exact: true })).toBeVisible();

  await evidence.getByRole("button", { name: "Open Cool ward.png" }).click();
  const viewer = page.getByRole("dialog", { name: "Cool ward.png" });
  await expect(viewer.getByRole("img", { name: "Cool ward.png" })).toHaveAttribute(
    "src",
    "/api/chart/actions/files/images/attWard.png",
  );
  await expect(viewer.getByText("1 of 2")).toBeVisible();
  await expect(viewer.getByRole("link", { name: "Download PDF" })).toHaveCount(0);

  await viewer.getByRole("button", { name: "Next" }).click();
  const pdf = page.getByRole("dialog", { name: "Heat guide.pdf" });
  await expect(pdf.locator("iframe")).toHaveAttribute(
    "src",
    "/api/chart/actions/files/documents/attGuide.pdf",
  );
  const download = pdf.getByRole("link", { name: "Download PDF" });
  await expect(download).toHaveAttribute(
    "href",
    "/api/chart/actions/documents/attGuide.pdf",
  );
  // The viewer sits above the action panel, so nothing covers its button.
  await download.click({ trial: true });

  // Escape closes the viewer only; the action stays open.
  await page.keyboard.press("Escape");
  await expect(pdf).toHaveCount(0);
  await expect(
    page.getByRole("dialog", {
      name: "Provide pregnancy-specific heat health counselling to pregnant women",
    }),
  ).toBeVisible();
  await page.screenshot({ path: "../outputs/e2e/web/action-attachments.png" });
});

test("an action without pictures or PDFs shows no attachments section", async ({
  page,
}) => {
  await installFakeApi(page);
  await page.goto(`${actionsUrl}&action=recEquipment`);
  await expect(panel(page)).toContainText("Ensure basic equipment");
  await expect(panel(page).getByRole("region", { name: "Evidence" })).toHaveCount(0);
  await expect(panel(page).getByRole("button", { name: "Evidence" })).toHaveCount(0);
  await expect(panel(page).getByText("Reference attachments")).toHaveCount(0);
});

test("the dashboard's actions scroll inside their box, keeping See all in view", async ({
  page,
}) => {
  await installFakeApi(page);
  // Many actions in every season, more than the box shows at once.
  const many = Array.from({ length: 24 }, (_, index) => ({
    ...actionList.items[0],
    id: `recMany${index}`,
    title: `Action ${index + 1}`,
    seasons: ["before", "during", "after"],
  }));
  await page.route("**/api/chart/actions*", (route: Route) =>
    json(route, { ...actionList, items: many }),
  );
  await page.goto("/dashboard/geo-in-mp?admin_unit=geo-in-mp-bhopal&outcome=lbw");

  const box = page.getByRole("region", { name: "Recommended actions" });
  const seasons = box.getByRole("group", { name: "Actions by season" });
  await expect(seasons.getByRole("button", { name: "Open Action 24" })).toHaveCount(3);
  await expect(seasons).toHaveCSS("overflow-y", "auto");
  await expect(seasons).toHaveCSS("max-height", "620px");
  const scroll = await seasons.evaluate((element) => ({
    client: element.clientHeight,
    content: element.scrollHeight,
  }));
  expect(scroll.client).toBeLessThanOrEqual(620);
  expect(scroll.content).toBeGreaterThan(scroll.client);
  // See all sits right below the scrolling list, not after every card.
  const seeAll = box.getByRole("link", { name: "See all recommended actions" });
  const listBox = (await seasons.boundingBox())!;
  const linkBox = (await seeAll.boundingBox())!;
  expect(linkBox.y - (listBox.y + listBox.height)).toBeLessThan(40);
});

import { expect, test, type Page, type Route } from "@playwright/test";

import { actionItems } from "./support/actions";
import { installFakeApi, json, type FakeApi } from "./support/fakeApi";

// The public action repository and "Suggest an action" (design frames 04,
// 04a and 05a–05e), with no sign-in. GET /actions?scope=generic and
// /actions/{id} are answered at the network boundary in the feed's shape;
// a suggestion's body is checked as the API receives it. Failure modes: the
// list or an action failing to load, an unknown action, required answers
// missing (Next and Send stay off), a refused send keeping the draft, and a
// draft lost on reload.

const flood = {
  ...actionItems[1],
  id: "recFlood",
  title: "Set up flood early warning for health facilities",
  summary: "Warn facilities before floods so they can move supplies.",
  hazards: ["Floods"],
  health_outcomes: ["Injury and displacement"],
  target_populations: ["Patients at health facilities"],
  action_types: ["Early warning and surveillance"],
  departments: ["Disaster management"],
  cost_level: "Low",
};
const generic = [actionItems[0], actionItems[1], flood];

async function openPublic(page: Page, path: string) {
  const api = await installFakeApi(page);
  const authorized: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/api/chart/") && request.headers()["authorization"])
      authorized.push(request.url());
  });
  api.on(/^\/api\/setup$/, (route) => json(route, { requiresOnboarding: false }));
  api.on(/^\/api\/chart\/actions$/, (route, url) =>
    url.searchParams.get("scope") === "generic"
      ? json(route, { country: null, source: "feed", published_at: "", items: generic })
      : json(route, { error: "NOT_THE_PUBLIC_LIST" }, 500),
  );
  api.on(/^\/api\/chart\/actions\/rec\w+$/, (route, url) => {
    const found = generic.find((action) => url.pathname.endsWith(`/${action.id}`));
    return found ? json(route, found) : json(route, { error: "ACTION_NOT_FOUND" }, 404);
  });
  // Pictures fail to load: their cards fall back to the action type's tile.
  await page.route("**/api/chart/actions/files/**", (route: Route) =>
    route.fulfill({ status: 404, body: "" }),
  );
  await page.goto(path);
  return { api, authorized };
}

test("a visitor searches and filters the action repository", async ({ page }) => {
  const { api, authorized } = await openPublic(page, "/actions");

  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Action repository");
  // Design system: the 44px page title in Fira Sans, the active nav link.
  await expect(page.getByRole("heading", { level: 1 })).toHaveCSS("font-size", "44px");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCSS(
    "font-family",
    /Fira Sans/,
  );
  await expect(
    page
      .getByRole("navigation", { name: "Main navigation" })
      .getByRole("link", { name: "Action repository" }),
  ).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("navigation", { name: "Breadcrumb" })).toHaveText(
    /CHART toolkit.*Action repository/,
  );
  const cards = page.getByRole("list", { name: "Actions" }).getByRole("link");
  await expect(cards).toHaveCount(3);
  await expect(page.getByRole("status")).toHaveText("Showing 3 of 3 actions");
  // Card titles are Fira 600 at 17px; hazard tags are the pink tint.
  await expect(cards.first().getByRole("heading")).toHaveCSS("font-size", "17px");
  await expect(cards.first().getByRole("heading")).toHaveCSS("font-weight", "600");
  // A picture that cannot load leaves the type's icon tile, not a broken image.
  await expect(cards.first().locator("img")).toHaveCount(0);
  await expect(cards.first()).toContainText("Behaviour change and communication");
  const tag = cards.first().getByRole("listitem").first();
  await expect(tag).toHaveText("Extreme heat");
  await expect(tag).toHaveCSS("background-color", "rgb(251, 233, 238)");
  await expect(tag).toHaveCSS("color", "rgb(163, 35, 63)");
  await expect(tag).toHaveCSS("height", "28px");
  // Only the generic list is read, anonymously.
  expect(api.requests.filter((r) => r.startsWith("GET /api/chart/actions"))).toEqual([
    "GET /api/chart/actions?scope=generic",
  ]);
  expect(authorized).toEqual([]);

  // Search covers the title, summary and tags; every word must match.
  const search = page.getByRole("searchbox", { name: "Search actions" });
  await expect(search).toHaveCSS("height", "48px");
  await search.fill("pregnant counselling");
  await expect(cards).toHaveCount(1);
  await expect(cards.first()).toContainText(
    "pregnancy-specific heat health counselling",
  );
  await search.fill("");
  // Filters offer the published values; they combine with the search.
  await page.getByRole("combobox", { name: "Climate hazard" }).click();
  await page.getByRole("option", { name: "Floods" }).click();
  await expect(cards).toHaveCount(1);
  await expect(page.getByRole("status")).toHaveText("Showing 1 of 3 actions");
  await search.fill("shelter");
  await expect(cards).toHaveCount(0);
  await expect(
    page.getByText("No actions match this search and these filters."),
  ).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(cards).toHaveCount(3);
  await expect(search).toHaveValue("");

  await expect(page.getByRole("link", { name: "+ Suggest an action" })).toHaveAttribute(
    "href",
    "/actions/suggest",
  );
  // A card opens its action.
  await cards.filter({ hasText: "flood early warning" }).click();
  await expect(page).toHaveURL(/\/actions\/recFlood$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(flood.title);
  expect(api.unhandled).toEqual([]);
});

test("an action opens with its steps, evidence and tags", async ({ page }) => {
  const { api } = await openPublic(page, `/actions/${actionItems[0].id}`);
  const action = actionItems[0];

  await expect(page.getByRole("heading", { level: 1 })).toHaveText(action.title);
  await expect(page.getByText(action.summary)).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Breadcrumb" })).toContainText(
    "Action repository",
  );
  // Opened directly, the one action is read, then the list for "next".
  await expect
    .poll(() => api.requests.filter((r) => r.startsWith("GET /api/chart/actions")))
    .toEqual(["GET /api/chart/actions?scope=generic"]);
  for (const heading of [
    "Description and key steps",
    "Rationale",
    "References",
    "Case studies",
  ])
    await expect(page.getByRole("heading", { level: 2, name: heading })).toBeVisible();
  await expect(page.getByText("Drink water often")).toBeVisible();
  await expect(
    page.getByRole("link", { name: "NRDC (2024) Heat and pregnancy" }),
  ).toHaveAttribute("href", "https://www.nrdc.org/heat");
  const facts = page.getByRole("complementary", { name: "About this action" });
  await expect(facts.locator("dt")).toHaveText([
    "Climate hazard",
    "Health outcome",
    "Target population",
    "Responsible department",
    "Responsible stakeholders",
    "Action type",
    "Level",
    "Timing",
    "Cost level",
    "Cost reasoning",
  ]);
  await expect(facts).toContainText("Before heat season");
  await expect(facts).toContainText("Uses existing outreach contacts.");
  await expect(facts.locator("dt").first()).toHaveCSS("text-transform", "uppercase");

  // Next action walks the repository.
  await page.getByRole("link", { name: /Next action/ }).click();
  await expect(page).toHaveURL(new RegExp(`/actions/${actionItems[1].id}$`));
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    actionItems[1].title,
  );
});

test("an unknown action and a failed list are explained", async ({ page }) => {
  await openPublic(page, "/actions/recNothing");
  await expect(page.locator("main").getByRole("alert")).toContainText(
    "This action is not in the public repository.",
  );
  await page.getByRole("link", { name: "Back to the action repository" }).click();
  await expect(page).toHaveURL(/\/actions$/);

  // The list fails (the first read and its automatic retry), then loads on
  // Try again.
  let calls = 0;
  await page.route(/\/api\/chart\/actions\?scope=generic$/, (route) =>
    ++calls <= 2
      ? route.fulfill({ status: 500, body: "{}" })
      : route.fulfill({
          contentType: "application/json",
          body: JSON.stringify({ items: generic }),
        }),
  );
  await page.reload();
  await expect(page.locator("main").getByRole("alert")).toContainText(
    "The action repository could not be loaded.",
  );
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(
    page.getByRole("list", { name: "Actions" }).getByRole("link"),
  ).toHaveCount(3);
});

async function suggestFlow(page: Page): Promise<{ api: FakeApi; sent: unknown[] }> {
  const { api } = await openPublic(page, "/actions/suggest");
  const sent: unknown[] = [];
  let attempts = 0;
  api.on(/^\/api\/chart\/actions\/submissions$/, (route) => {
    sent.push(route.request().postDataJSON());
    return ++attempts === 1
      ? json(route, { error: "ACTION_SUBMISSION_UNAVAILABLE" }, 503)
      : json(route, { status: "pending_review" }, 201);
  });
  return { api, sent };
}

test("a visitor suggests an action step by step", async ({ page }) => {
  const { sent } = await suggestFlow(page);
  const steps = page.getByRole("list", { name: "Steps" }).getByRole("listitem");
  const next = (name: string) => page.getByRole("button", { name: `Next: ${name}` });

  // 05a · Where it applies.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Suggest a new action",
  );
  await expect(steps).toHaveCount(7);
  await expect(steps.first()).toHaveAttribute("aria-current", "step");
  await expect(page.locator("main").getByRole("heading", { level: 2 })).toHaveText(
    "Where does this action apply?",
  );
  await expect(page.getByRole("radio", { name: /All countries/ })).toBeChecked();
  await expect(page.getByText("Start generic, then go specific")).toBeVisible();
  await page.getByText("India only").click();
  await page.getByLabel("Name").fill("Asha Rao");
  await expect(page.getByLabel("Name")).toHaveCSS("height", "44px");
  await next("The action").click();

  // 05b · The action: title and summary are required.
  await expect(page.locator("main").getByRole("heading", { level: 2 })).toHaveText(
    "The action",
  );
  // Next stays off until the required fields are filled, and says why in red.
  await expect(next("What to do")).toBeDisabled();
  const needs = page.locator("#suggest-needs");
  await expect(needs).toHaveText("* To continue: Add a title. Add a one-line summary.");
  await expect(needs).toHaveCSS("color", "rgb(163, 35, 63)");
  await expect(page.getByText("*", { exact: true }).first()).toHaveCSS(
    "color",
    "rgb(163, 35, 63)",
  );
  // A started but too-short title is marked on the field itself.
  await page.getByLabel(/^Title/).fill("Pr");
  await expect(page.getByLabel(/^Title/)).toHaveAttribute("aria-invalid", "true");
  await page.getByLabel(/^Title/).fill("Provide shaded waiting areas at clinics");
  await expect(page.getByLabel(/^Title/)).not.toHaveAttribute("aria-invalid", "true");
  await expect(page.getByText("39/110")).toBeVisible();
  await page.getByLabel(/^One-line summary/).fill("Shade and water while women wait.");
  const heat = page.getByRole("group", { name: "Climate hazard" }).getByRole("button", {
    name: "Extreme heat",
  });
  await heat.click();
  await expect(heat).toHaveAttribute("aria-pressed", "true");
  await expect(heat).toHaveCSS("height", "28px");
  await page
    .getByRole("group", { name: "Target population" })
    .getByRole("button", { name: "Pregnant women" })
    .click();

  // The draft survives a reload; the steps start again from the top.
  await page.reload();
  await page.getByRole("button", { name: "Step 2 The action" }).click();
  await expect(page.getByLabel(/^Title/)).toHaveValue(
    "Provide shaded waiting areas at clinics",
  );
  await next("What to do").click();

  // 05c · What to do: an India-only action offers only the India layer.
  await expect(page.getByRole("button", { name: /Add Kenya detail/ })).toHaveCount(0);
  await page.getByLabel(/^Description and key steps/).fill("Set up shade.");
  await expect(next("Who's responsible")).toBeDisabled();
  await expect(needs).toContainText(/Describe the key steps in at least 20/);
  await page
    .getByLabel(/^Description and key steps/)
    .fill("Set up shade, seating and drinking water at every clinic.");
  await page.getByRole("button", { name: "+ Add India detail to description" }).click();
  await page.getByLabel("India detail (optional)").fill("In India, use untied funds.");
  await page
    .getByRole("group", { name: "When should this happen?" })
    .getByRole("button", { name: "Before season" })
    .click();
  await expect(needs).toHaveCount(0);
  await next("Who's responsible").click();

  // Steps 4–6.
  await page.getByLabel("Responsible department").fill("Health\nPublic works");
  await next("Why and cost").click();
  await page
    .getByRole("group", { name: "Cost level" })
    .getByRole("button", { name: "Low" })
    .click();
  await next("Evidence").click();
  await page
    .getByLabel("References")
    .fill("WHO (2024) Heat and health: https://who.int");
  await next("Review and submit").click();

  // 05d · Review: what was typed, gaps marked, Edit goes back to the step.
  await expect(page.locator("main").getByRole("heading", { level: 2 })).toHaveText(
    "Review and submit",
  );
  const where = page.getByRole("region", { name: "Where it applies" });
  await expect(where).toContainText("India only");
  await expect(where).toContainText("Asha Rao");
  const what = page.getByRole("region", { name: "What to do" });
  await expect(what).toContainText("India: In India, use untied funds.");
  await expect(page.getByRole("region", { name: "Why and cost" })).toContainText(
    "Not filled in",
  );
  await page.getByRole("button", { name: "Edit Why and cost" }).click();
  await expect(page.locator("main").getByRole("heading", { level: 2 })).toHaveText(
    "Why and cost",
  );
  await page
    .getByLabel("Rationale")
    .fill("Heat in pregnancy raises the risk of low birth weight.");
  await page.getByRole("button", { name: /Review and submit/ }).click();

  // A refused send keeps everything; the second try is sent.
  await page.getByRole("button", { name: "Send suggestion" }).click();
  await expect(page.locator("main").getByRole("alert")).toContainText(
    "could not be sent just now",
  );
  await expect(page.getByRole("region", { name: "The action" })).toContainText(
    "Provide shaded waiting areas at clinics",
  );
  await page.getByRole("button", { name: "Send suggestion" }).click();

  // 05e · Sent.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "Thank you, your suggestion has been sent",
  );
  await expect(page.getByText(/\(india only\) is waiting for review/)).toBeVisible();
  expect(sent).toHaveLength(2);
  expect(sent[1]).toMatchObject({
    scope: "IN",
    submitter: { name: "Asha Rao", organisation: "", email: "" },
    title: "Provide shaded waiting areas at clinics",
    summary: "Shade and water while women wait.",
    description: "Set up shade, seating and drinking water at every clinic.",
    description_in: "In India, use untied funds.",
    description_ke: "",
    hazards: ["Extreme heat"],
    target_populations: ["Pregnant women"],
    timing: ["Before season"],
    departments: ["Health", "Public works"],
    cost_level: "Low",
    rationale: "Heat in pregnancy raises the risk of low birth weight.",
    references: "WHO (2024) Heat and health: https://who.int",
  });

  // The draft is gone: another suggestion starts empty.
  await page.getByRole("button", { name: "Suggest another action" }).click();
  await page.getByRole("button", { name: "Step 2 The action" }).click();
  await expect(page.getByLabel(/^Title/)).toHaveValue("");
  await page.reload();
  await page.getByRole("button", { name: "Step 2 The action" }).click();
  await expect(page.getByLabel(/^Title/)).toHaveValue("");
});

test("without the required answers, Send stays off and says what is missing", async ({
  page,
}) => {
  const { sent } = await suggestFlow(page);
  await page.getByRole("button", { name: /Review and submit/ }).click();
  await expect(page.getByRole("region", { name: "The action" })).toContainText(
    "Not filled in",
  );
  const send = page.getByRole("button", { name: "Send suggestion" });
  await expect(send).toBeDisabled();
  await expect(page.locator("#suggest-needs")).toContainText(
    "Add a title. Add a one-line summary. Describe the key steps",
  );
  // Edit leads to the gap.
  await page.getByRole("button", { name: "Edit The action" }).click();
  await expect(page.locator("main").getByRole("heading", { level: 2 })).toHaveText(
    "The action",
  );
  expect(sent).toEqual([]);
});

test("cards with pictures line up at every width", async ({ page }) => {
  // Real pictures of very different shapes: a tall one, a wide one, and one
  // card with none.
  const picture = (width: number, height: number, fill: string) =>
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><rect width="100%" height="100%" fill="${fill}"/></svg>`;
  const withPictures = [
    {
      ...actionItems[0],
      thumbnail: { url: "x/images/tall.svg", filename: "tall.svg" },
    },
    {
      ...actionItems[1],
      thumbnail: { url: "x/images/wide.svg", filename: "wide.svg" },
    },
    flood,
  ];
  const api = await installFakeApi(page);
  api.on(/^\/api\/setup$/, (route) => json(route, { requiresOnboarding: false }));
  api.on(/^\/api\/chart\/actions$/, (route) =>
    json(route, {
      country: null,
      source: "feed",
      published_at: "",
      items: withPictures,
    }),
  );
  await page.route("**/api/chart/actions/files/images/*.svg", (route: Route) =>
    route.fulfill({
      contentType: "image/svg+xml",
      body: route.request().url().includes("tall")
        ? picture(300, 900, "#2f6f4e")
        : picture(1600, 300, "#a3233f"),
    }),
  );

  for (const width of [1440, 1100, 820, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/actions");
    const cards = page.getByRole("list", { name: "Actions" }).getByRole("link");
    await expect(cards).toHaveCount(3);
    await expect(cards.locator("img")).toHaveCount(2);
    await page.waitForFunction(() =>
      [...document.querySelectorAll("img")].every((img) => img.complete),
    );
    const layout = await cards.evaluateAll((links) =>
      links.map((link) => {
        const card = link.getBoundingClientRect();
        const tile = link.firstElementChild!.getBoundingClientRect();
        const img = link.querySelector("img")?.getBoundingClientRect() ?? null;
        const title = link.querySelector("h2")!.getBoundingClientRect();
        return {
          card: { x: card.x, y: card.y, w: card.width },
          tile: { x: tile.x, y: tile.y, w: tile.width, h: tile.height },
          img: img && { x: img.x, y: img.y, w: img.width, h: img.height },
          titleTop: title.top,
        };
      }),
    );
    for (const item of layout) {
      // Every tile is the same 190px band, flush with its card's border.
      expect(item.tile.h).toBeCloseTo(190, 0);
      expect(Math.abs(item.tile.w - item.card.w)).toBeLessThanOrEqual(2);
      // A picture fills its tile exactly, whatever its own shape.
      if (item.img) {
        expect(item.img.x).toBeCloseTo(item.tile.x, 0);
        expect(item.img.y).toBeCloseTo(item.tile.y, 0);
        expect(item.img.w).toBeCloseTo(item.tile.w, 0);
        expect(item.img.h).toBeCloseTo(item.tile.h, 0);
      }
    }
    // Cards in a row start their titles on the same line.
    const rows = new Map<number, number[]>();
    for (const item of layout) {
      const key = Math.round(item.card.y);
      rows.set(key, [...(rows.get(key) ?? []), item.titleTop]);
    }
    for (const tops of rows.values())
      expect(Math.max(...tops) - Math.min(...tops)).toBeLessThanOrEqual(1);
    // The picture keeps the card's rounded top corners.
    await expect(cards.first()).toHaveCSS("overflow", "hidden");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
    ).toBe(true);
    await page.screenshot({
      path: `../outputs/e2e/web/actions-pictures-${width}.png`,
      fullPage: true,
    });
  }
});

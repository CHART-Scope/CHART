import { expect, test } from "@playwright/test";

import { installFakeApi, json } from "./support/fakeApi";

// `/onboarding?preview=1`: the setup wizard for a reviewer, on an
// installation that is already set up. No sign-in, nothing saved: the
// public setup choices and the action count are read as in real setup, and
// "Launch CHART" never reaches POST /setup/complete or the installation reset.

const testland = {
  countryCode: "TL",
  countryName: "Testland",
  rootId: "geo-tl",
  rootPath: "/testland",
  levels: [{ key: "geo_level_1", label: "County", sortOrder: 1 }],
  places: [
    {
      placeCode: "alpha",
      id: "geo-tl-alpha",
      name: "Alpha",
      level: "geo_level_1",
      levelLabel: "County",
      parentPlaceCode: null,
      path: "/testland/alpha",
      sortOrder: 1,
      predictionSupported: true,
    },
  ],
};

async function openPreview(page: import("@playwright/test").Page) {
  const api = await installFakeApi(page);
  // Already set up: real setup would send this visitor away.
  api.on(/^\/api\/setup$/, (route) =>
    json(route, {
      completed: true,
      requiresOnboarding: false,
      collaboratingSectorIds: [],
      counts: { geographies: 12, workspaceMembers: 4 },
    }),
  );
  api.on(/^\/api\/setup\/options$/, (route) =>
    json(route, {
      sectors: [
        { id: "health", label: "Health" },
        { id: "water", label: "Water" },
      ],
      geographies: [testland],
    }),
  );
  api.on(/^\/api\/chart\/actions$/, (route) =>
    json(route, { country: null, source: "feed", published_at: "", items: [] }),
  );
  const authorized: string[] = [];
  page.on("request", (request) => {
    if (request.headers()["authorization"]) authorized.push(request.url());
  });
  await page.goto("/onboarding?preview=1");
  return { api, authorized };
}

test("a reviewer walks through setup in preview and nothing is saved", async ({
  page,
}) => {
  const { api, authorized } = await openPreview(page);

  // No sign-in, no redirect away from a set-up installation.
  await expect(page).toHaveURL(/\/onboarding\?preview=1$/);
  const banner = page.getByRole("status").filter({ hasText: "Preview" });
  await expect(banner).toContainText("Nothing you choose here is saved");
  // A status tint with full-strength text (design system).
  await expect(banner).toHaveCSS("color", "rgb(154, 74, 28)");
  await expect(page.getByText("Step 1 of 4 · Country")).toBeVisible();

  await page.getByRole("combobox", { name: "— Choose a country —" }).click();
  await page.getByRole("option", { name: "Testland" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("combobox", { name: "— Choose a level —" }).click();
  await page.getByRole("option", { name: "County" }).click();
  await page.getByRole("combobox", { name: "— Choose —" }).click();
  await page.getByRole("option", { name: "Alpha" }).click();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Health" }).first().click();
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByText("Step 4 of 4 · CHART workspace")).toBeVisible();
  // The banner stays in view on every step.
  await expect(banner).toBeInViewport();
  // The wizard fits under the banner: no page scroll.
  expect(
    await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight),
  ).toBe(true);
  await page.screenshot({ path: "../outputs/e2e/web/onboarding-preview-review.png" });

  await page.getByRole("button", { name: "Launch CHART" }).click();
  await expect(
    page.getByRole("heading", { name: "That is the end of setup" }),
  ).toBeVisible();
  await expect(page.getByText("In this preview nothing was saved.")).toBeVisible();
  await page.screenshot({ path: "../outputs/e2e/web/onboarding-preview-done.png" });

  // Nothing was written: no setup completion, no reset, no signed-in call.
  const writes = api.requests.filter((item) => !item.startsWith("GET "));
  expect(writes).toEqual([]);
  expect(authorized).toEqual([]);
  // The wizard's draft is not left behind for a real setup on this browser.
  const draft = await page.evaluate(() =>
    window.localStorage.getItem("chart:onboarding"),
  );
  expect(draft === null || JSON.parse(draft).state.country === null).toBe(true);

  // It can be run again from the start.
  await page.getByRole("button", { name: "Start the preview again" }).click();
  await expect(page.getByText("Step 1 of 4 · Country")).toBeVisible();
});

test("a preview that cannot load its choices says so and can retry", async ({
  page,
}) => {
  const api = await installFakeApi(page);
  let fail = true;
  api.on(/^\/api\/setup\/options$/, (route) =>
    fail
      ? json(route, { error: "UNAVAILABLE" }, 503)
      : json(route, {
          sectors: [{ id: "health", label: "Health" }],
          geographies: [testland],
        }),
  );
  api.on(/^\/api\/chart\/actions$/, (route) =>
    json(route, { country: null, source: "feed", published_at: "", items: [] }),
  );
  await page.goto("/onboarding?preview=1");
  await expect(
    page.getByRole("heading", { name: "The preview could not open" }),
  ).toBeVisible();
  await expect(page.getByText("CHART setup choices are unavailable.")).toBeVisible();
  fail = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Step 1 of 4 · Country")).toBeVisible();
});

test("without preview, setup still needs a sign-in", async ({ page }) => {
  const api = await installFakeApi(page);
  api.on(/^\/api\/setup$/, (route) =>
    json(route, {
      completed: false,
      requiresOnboarding: true,
      collaboratingSectorIds: [],
      counts: { geographies: 0, workspaceMembers: 0 },
    }),
  );
  await page.goto("/onboarding");
  await expect(page.getByText("Preview", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Launch CHART" })).toHaveCount(0);
});

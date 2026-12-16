import { expect, test } from "@playwright/test";

import { inboxCount, newestEmail, signInWithEmailCode as signIn } from "./emailCode";

const evidenceDir = process.env.CHART_E2E_EVIDENCE!;

test("a public proposal alerts reviewers without publishing or emailing its content", async ({
  page,
}) => {
  const reviewer = "reviewers@example.invalid";
  const before = await inboxCount(page, reviewer);
  await page.goto("/");
  await page.getByRole("button", { name: "Suggest an action" }).click();
  const form = page.getByRole("dialog", { name: "Suggest an action" });
  const title = "Shade rural clinic entrances";
  await form.getByLabel("Action title").fill(title);
  await form
    .getByLabel(/What should/)
    .fill("Add shade to protect people waiting outside clinics.");
  await form.getByLabel(/Supporting evidence/).fill("Synthetic private note");
  await form.getByRole("button", { name: "Submit for review" }).click();
  await expect(form.getByRole("status")).toContainText("pending review");
  const mail = await newestEmail(page, reviewer, before);
  expect(mail.Subject).toBe("CHART action pending review");
  expect(mail.Text).toContain("Generic actions");
  expect(mail.Text).not.toContain(title);
  expect(mail.Text).not.toContain("Synthetic private note");
  const feed = await page.request.get("/api/chart/actions");
  expect(feed.ok()).toBeTruthy();
  expect(await feed.text()).not.toContain(title);
});

test("a planner opens Kajiado's recommended actions and their evidence", async ({
  page,
}) => {
  test.setTimeout(150_000);
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));
  page.on("response", (response) => {
    if (response.url().includes("/api/chart/") && response.status() >= 500)
      failures.push(`${response.status()} ${new URL(response.url()).pathname}`);
  });
  await signIn(page, "kenya-planner");

  // Regression: the planning sentence named the domain "unspecified".
  await page.goto("/plan");
  const domain = page.getByRole("combobox", { name: "Choose the health domain" });
  await expect(domain).toContainText("Maternal, newborn and child health");
  await expect(page.locator("body")).not.toContainText(/unspecified/i);
  await expect(page.getByRole("heading", { name: "Saved plans" })).toBeVisible();

  // The dashboard shows data, not a plan: plans are saved from Configure plan
  // (configure-plan-live.spec.ts), never from the data view.
  await page.goto(
    "/dashboard/geo-ke-kajiado?outcome=lbw&view=projection&period=2027-2031",
  );
  const outlook = page.getByTestId("heat-outlook");
  await expect(outlook.getByTestId("outlook-estimate")).toContainText("%");
  await expect(page.getByRole("button", { name: "Save plan" })).toHaveCount(0);

  await page.goto("/dashboard/geo-ke-kajiado/actions?outcome=lbw&season=before");
  await expect(
    page.getByRole("heading", { name: "Recommended actions", level: 1 }),
  ).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Timeframe" })).toContainText(
    "Before heat season",
  );
  // Kenya's actions from the published feed (e2e/fixtures/airtable_actions.json),
  // never India's or a Draft.
  const repository = page.getByRole("list", { name: "Before heat season actions" });
  await expect(repository).toContainText("Counsel pregnant women on heat");
  await expect(repository).not.toContainText("County heat early warning");
  await expect(repository).not.toContainText("Cool shelters in markets");
  await page.goto(
    "/dashboard/geo-ke-kajiado/actions?outcome=under_5_mortality&season=before",
  );
  await expect(repository).toContainText("County heat early warning");
  await expect(repository).not.toContainText("Counsel pregnant women on heat");
  await expect(
    repository
      .getByRole("button")
      .filter({ hasText: "County heat early warning" })
      .locator("img"),
  ).toHaveCount(0);
  await page.goto("/dashboard/geo-ke-kajiado/actions?outcome=lbw&season=before");
  await expect(repository).toContainText("Counsel pregnant women on heat");
  await expect(repository).not.toContainText("Act on IMD heat alerts");
  await expect(page.locator("body")).not.toContainText("Unreviewed draft action");
  const first = "Counsel pregnant women on heat";
  const card = repository.getByRole("button").filter({ hasText: first });
  // The card shows the action's published thumbnail in the 92 × 70 slot;
  // an action without one keeps its action-type emoji.
  const thumbnail = card.locator("img");
  await expect(thumbnail).toHaveAttribute(
    "src",
    /\/v1\/images\/attE2EThumb00001\.png$/,
  );
  expect(await thumbnail.boundingBox()).toMatchObject({ width: 92, height: 70 });
  await card.click();
  await expect(page).toHaveURL(/action=/);
  const detail = page.getByRole("dialog", { name: first });
  await expect(detail).toBeVisible();
  // Kenya's own wording replaces the generic stakeholders and description.
  await expect(detail.getByRole("region", { name: "Stakeholders" })).toContainText(
    "CHP",
  );
  await expect(detail.getByRole("region", { name: "Steps" })).toContainText(
    "Community health promoters counsel",
  );
  // The panel opens on the action's cover picture at 4:3 and states the
  // structured trigger.
  const overview = detail.getByRole("region", { name: "Overview" });
  const cover = overview.locator("img").first();
  await expect(cover).toHaveAttribute("src", /\/v1\/images\/attE2EThumb00001\.png$/);
  const coverBox = await cover.boundingBox();
  expect(coverBox!.width / coverBox!.height).toBeCloseTo(4 / 3, 1);
  for (const fact of ["Orange", "37.5 °C", "3 days", "Met service heat alert"]) {
    await expect(overview).toContainText(fact);
  }
  // Reference attachments: the supporting picture and the PDF's first page
  // as tiles; a tile opens the viewer, and the PDF downloads from there,
  // through the API under its own name.
  const evidence = detail.getByRole("region", { name: "Evidence" });
  await expect(evidence.getByText("Reference attachments")).toBeVisible();
  await expect(evidence.getByRole("link", { name: /Download/ })).toHaveCount(0);
  const guide = evidence.getByRole("button", {
    name: "Open Heat guide – midwives.pdf",
  });
  await expect(guide.locator("img")).toHaveAttribute(
    "src",
    /\/v1\/documents\/attE2EGuide00001-preview\.png$/,
  );
  await guide.click();
  const preview = page.getByRole("dialog", { name: "Heat guide – midwives.pdf" });
  await expect(preview.locator("iframe")).toHaveAttribute(
    "src",
    /\/v1\/documents\/attE2EGuide00001\.pdf$/,
  );
  const download = preview.getByRole("link", { name: "Download PDF" });
  await expect(download).toHaveAttribute(
    "href",
    "/api/chart/actions/documents/attE2EGuide00001.pdf",
  );
  // The viewer sits above the action panel: its Download button is not
  // covered (a trial click fails on a covered element).
  await download.click({ trial: true });
  await preview.getByRole("button", { name: "Previous" }).click();
  await expect(
    page
      .getByRole("dialog", { name: "counselling.png" })
      .getByRole("img", { name: "counselling.png" }),
  ).toHaveAttribute("src", /\/v1\/images\/attE2EImage00001\.png$/);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "counselling.png" })).toHaveCount(0);
  await expect(detail).toBeVisible();
  await expect(detail.getByRole("link", { name: /WHO heat guide/ })).toHaveAttribute(
    "href",
    "https://www.who.int/e2e-heat",
  );
  await page.reload();
  await expect(page.getByRole("dialog", { name: first })).toBeVisible();
  await page.screenshot({
    path: `${evidenceDir}/kajiado-recommendations.png`,
    fullPage: true,
  });

  // Open a VRA-style link to an action without a low birth weight tag.
  await page.goto("/dashboard/geo-ke-kajiado/actions?action=recE2EKenya000001");
  const warning = page.getByRole("dialog", { name: "County heat early warning" });
  await expect(warning).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(warning).toHaveCount(0);
  await page.getByRole("button", { name: "Gantt chart", exact: true }).click();
  await expect(page).toHaveURL(/view=gantt/);
  await expect(page).not.toHaveURL(/outcome=/);
  await expect(
    page.getByRole("button", { name: /County heat early warning/ }),
  ).toBeVisible();

  // A removed or foreign plan link fails explicitly, not silently.
  await page.goto(
    "/dashboard/geo-ke/actions?outcome=lbw&plan=00000000-0000-4000-8000-000000000000",
  );
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "This plan no longer exists.",
  );
  await expect(
    page.getByRole("heading", { name: "Recommended actions", level: 1 }),
  ).toBeVisible();
  expect(failures).toEqual([]);
});

test("an administrator chooses the insight model from the provider's list", async ({
  page,
}) => {
  test.setTimeout(120_000);
  await signIn(page, "typography-admin");
  // About CHART first, then Learning hub above the Planning center.
  await expect(
    page.getByRole("navigation", { name: "Main" }).getByRole("link"),
  ).toHaveText(["About CHART", "Learning hub", "Planning center", "Settings"]);
  await page.goto("/settings?tab=recommendations");
  const card = page.getByRole("region", {
    name: "How actions are ranked and explained",
  });
  await expect(card).toContainText("Anthropic: Set ANTHROPIC_API_KEY");
  const provider = card.getByRole("combobox", { name: "Insight provider" });
  await provider.click();
  await page.getByRole("option", { name: "OpenAI or compatible server" }).click();
  const model = card.getByRole("combobox", { name: "Model" });
  await model.click();
  await expect(page.getByRole("option", { name: "stub-fail" })).toBeVisible();
  await page.getByRole("option", { name: "stub-small" }).click();
  await expect(card.getByText("Listed by the provider.")).toBeVisible();
  await card.getByRole("button", { name: "Save recommendation settings" }).click();
  await expect(card.getByRole("status")).toContainText("Saved.");
  await page.screenshot({ path: `${evidenceDir}/recommendation-settings.png` });

  await page.reload();
  const reloaded = page.getByRole("region", {
    name: "How actions are ranked and explained",
  });
  await expect(reloaded.getByRole("combobox", { name: "Model" })).toContainText(
    "stub-small",
  );
  // Restore the installation default for the rest of the suite.
  await reloaded.getByRole("combobox", { name: "Insight provider" }).click();
  await page.getByRole("option", { name: "Template (no AI)" }).click();
  await reloaded.getByRole("button", { name: "Save recommendation settings" }).click();
  await expect(reloaded.getByRole("status")).toContainText("Saved.");
});

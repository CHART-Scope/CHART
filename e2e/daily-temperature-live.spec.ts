import { expect, test } from "@playwright/test";

import { signInWithEmailCode } from "./emailCode";

// The dashboard's daily-temperature switch: CHART's ERA5 series from the
// database and the Expert Analytics downscaled series read live from that
// service, for a Kenyan county and a Madhya Pradesh place.
for (const [country, username, frame, place] of [
  ["KE", "kenya-planner", "geo-ke", "geo-ke-kajiado"],
  [
    "IN",
    "india-planner",
    "geo-in-madhya-pradesh",
    "geo-in-madhya-pradesh-division-bhopal",
  ],
]) {
  test(`${country}: the daily temperature switch shows ERA5 and the downscaled series`, async ({
    page,
  }) => {
    await signInWithEmailCode(page, username);
    await page.goto(
      `/dashboard/${frame}?admin_unit=${place}&outcome=lbw&month=2026-09`,
    );
    const panel = page.getByTestId("daily-temperature");
    await expect(panel).toBeVisible();
    const era5 = panel.getByRole("button", { name: "ERA5 (CHART)", exact: true });
    const downscaled = panel.getByRole("button", {
      name: "Downscaled (Expert Analytics)",
      exact: true,
    });
    // ERA5 first: the seeded days are drawn and the source named.
    await expect(era5).toHaveAttribute("aria-pressed", "true");
    await expect(panel).toHaveAttribute("data-source", "era5");
    await expect(panel.getByRole("img")).toHaveAttribute(
      "aria-label",
      /ERA5 daily maximum/,
    );
    await expect(panel).toContainText("Copernicus ERA5");
    // Design system: toggle buttons are Fira Sans 600 at the control height.
    await expect(era5).toHaveCSS("font-weight", "600");
    await expect(era5).toHaveCSS("min-height", "34px");
    // Switch to the downscaled series, served live by Expert Analytics.
    await expect(downscaled).toBeEnabled({ timeout: 60_000 });
    await downscaled.click();
    await expect(downscaled).toHaveAttribute("aria-pressed", "true");
    await expect(panel).toHaveAttribute("data-source", "downscaled");
    await expect(panel.getByRole("img")).toHaveAttribute(
      "aria-label",
      /Downscaled daily/,
    );
    await expect(panel).toContainText("Expert Analytics downscaling");
    await expect(panel).toContainText(/mean of \d+ sub-regions/);
    await expect(panel.getByRole("alert")).toHaveCount(0);
    await page.screenshot({
      path: `${process.env.CHART_E2E_EVIDENCE}/${country}-daily-temperature.png`,
      fullPage: true,
    });
    // Back to ERA5 keeps the data (no refetch, no error).
    await era5.click();
    await expect(panel).toHaveAttribute("data-source", "era5");
  });
}

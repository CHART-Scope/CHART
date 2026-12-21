import { expect, test } from "@playwright/test";

for (const query of ["vra=1", "layer=vulnerability"]) {
  test(
    "public Explore ignores private overlays and actions for " + query,
    async ({ page }) => {
      const reads: string[] = [];
      page.on("request", (request) => {
        const path = new URL(request.url()).pathname;
        if (/^\/api\/chart\/(vra|actions)(\/|$)/.test(path)) reads.push(path);
      });
      await page.goto("/explore?frame=geo-ke&outcome=lbw&" + query);
      await expect(page.getByTestId("explore-estimate")).toBeVisible();
      await expect(page.getByRole("switch", { name: /Vulnerability/ })).toHaveCount(0);
      await expect(page.getByRole("button", { name: "See actions" })).toHaveCount(0);
      await expect(page.getByRole("button", { name: "Log in" })).toBeVisible();
      await expect(page.getByTestId("explore-act")).toHaveCount(0);
      expect(reads).toEqual([]);
    },
  );
}

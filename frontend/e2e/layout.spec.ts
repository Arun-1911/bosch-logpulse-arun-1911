import { expect, test } from "@playwright/test";

/** Phone width: no view may scroll sideways (wide tables scroll inside their own container). */
const PATHS = ["/", "/datasets", "/explore", "/anomalies", "/incidents", "/risk", "/root-cause", "/recommendations", "/advisor", "/agents"];

test.use({ viewport: { width: 375, height: 812 } });

for (const path of PATHS) {
  test(`${path} fits a phone screen`, async ({ page }) => {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("status")).toHaveCount(0);
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(1);
  });
}

test("an unknown route shows the not-found page", async ({ page }) => {
  await page.goto("/no-such-view");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("link", { name: /overview/i }).first()).toBeVisible();
});

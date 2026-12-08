import { type Page, expect, test } from "@playwright/test";

/**
 * Rehearses docs/DEMO_SCRIPT.md step by step on the real data: every number the script tells the
 * presenter to point at must be on screen. Runs only with E2E_REAL=1 (the synthetic data has other numbers).
 */
test.skip(process.env.E2E_REAL !== "1", "demo rehearsal needs the real datasets (E2E_REAL=1)");
test.describe.configure({ mode: "serial" });

const body = (page: Page) => page.locator("body");

test("1-2. overview, datasets and template accuracy", async ({ page }) => {
  await page.goto("/");
  for (const ds of ["openstack", "bgl"]) {
    await expect(page.getByTestId(`overview-${ds}`).getByText(/incidents with a supported hypothesis/)).toBeVisible();
  }
  await page.goto("/datasets");
  await expect(page.getByText("ingested", { exact: true })).toHaveCount(2);
  await page.goto("/explore?ds=openstack");
  const acc = page.getByTestId("template-accuracy");
  await expect(acc).toContainText("0.979");
  await expect(acc).toContainText("0.965");
});

test("3. anomaly detection evaluation and its false positive", async ({ page }) => {
  await page.goto("/anomalies?ds=openstack");
  const scores = page.getByTestId("detector-scores");
  await expect(scores).toContainText("4/4 = 1.00 [0.40–1.00]");
  await expect(scores).toContainText("4/5 = 0.80 [0.28–0.99]");
  await expect(scores).toContainText("21.3 s");
  const fps = page.getByTestId("false-positives");
  await fps.locator("summary").click();
  await expect(fps).toContainText("d7d68893");
  await expect(fps).toContainText("'boot' phase took 19.81s; threshold 15.37s");
  await page.getByRole("tab", { name: /BlueGene/ }).click();
  await expect(page.getByTestId("detector-scores")).toContainText("635/635");
});

test("4. incident INC-0003 with its grouping reasons and evidence graph", async ({ page }) => {
  await page.goto("/incidents?ds=openstack");
  await page.getByTestId("incident-list").getByRole("button", { name: /INC-0003/ }).click();
  await expect(body(page)).toContainText("Why these were grouped");
  await expect(body(page)).toContainText("same session");
  const graph = page.getByTestId("evidence-graph");
  await expect(graph).toContainText("correlation, not causation");
  await graph.getByRole("button", { name: "Show as table" }).click();
  await expect(page.getByTestId("graph-table")).toBeVisible();
});

test("5. root cause of INC-0003 and INC-0008, BGL family above and template below baseline", async ({ page }) => {
  await page.goto("/root-cause?ds=openstack&incident=INC-0003");
  const detail = page.getByTestId("rca-detail");
  await expect(detail).toContainText("22.4-34.6 s against a typical 13.1 s");
  await expect(detail).toContainText("strong");
  await expect(detail.getByTestId("considered")).toContainText("Checked and ruled out");
  await page.goto("/root-cause?ds=openstack&incident=INC-0008");
  await expect(page.getByTestId("rca-detail")).toContainText("8.8 h");
  await expect(page.getByTestId("rca-detail")).toContainText("missing data, not a slow build");
  await page.goto("/root-cause?ds=bgl");
  const ev = page.getByTestId("rca-evaluation");
  await expect(ev).toContainText("87/134");
  await expect(ev).toContainText("23/134");
  await expect(ev).toContainText("85/134");
});

test("6. prediction: OpenStack early warning, BGL without skill, precursor", async ({ page }) => {
  await page.goto("/risk?ds=openstack");
  await expect(body(page)).toContainText("29.2");
  await expect(body(page)).toContainText("21.3 s");
  await page.goto("/risk?ds=bgl");
  await expect(body(page)).toContainText("not a probability");
  await expect(body(page)).toContainText("0.94");
  await expect(body(page)).toContainText("1.75");
  await expect(page.getByTestId("precursor-table")).toContainText("T349");
});

test("7. advisor: grounded answer, chip to the incident, refusal, no probability", async ({ page }) => {
  await page.goto("/advisor?ds=openstack");
  const ask = async (q: string) => {
    await page.getByLabel("Question").fill(q);
    await page.getByRole("button", { name: "Ask" }).click();
  };
  await ask("Why did INC-0003 happen?");
  const first = page.getByTestId("answer").nth(0);
  await expect(first.getByText(/✓ grounded · \d+ citations/)).toBeVisible();
  await expect(first).toContainText("22.4-34.6 s");
  await ask("What is the CPU usage on the nodes?");
  await expect(page.getByTestId("answer").nth(1)).toContainText("declined: not in the stored results");
  await ask("What is the probability of failure?");
  await expect(page.getByTestId("answer").nth(2)).toContainText("does not estimate probabilities");
  await first.getByTestId("citation").first().click();
  await expect(page).toHaveURL(/\/root-cause\?ds=openstack&incident=INC-0003/);
  await page.goto("/advisor?ds=bgl");
  await ask("How accurate is the root-cause analysis?");
  const bgl = page.getByTestId("answer");
  await expect(bgl).toContainText("87/134");
  await expect(bgl).toContainText("23/134");
  await expect(bgl).toContainText("85/134");
});

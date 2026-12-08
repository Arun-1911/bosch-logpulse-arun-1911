import { type Page, expect, test } from "@playwright/test";

/**
 * Every view against the real backend. Assertions are about structure and links, not exact numbers,
 * so the same specs run on the synthetic data (CI) and the real datasets (E2E_REAL=1).
 */
const DATASETS = ["openstack", "bgl"] as const;

const VIEWS = [
  { path: "/explore", testid: "explore" },
  { path: "/anomalies", testid: "anomalies" },
  { path: "/incidents", testid: "incidents" },
  { path: "/risk", testid: "prediction" },
  { path: "/root-cause", testid: "rca" },
  { path: "/recommendations", testid: "recommendations" },
  { path: "/advisor", testid: "advisor" },
] as const;

/** Fails the test on any console error or failed API call (other than 404s a view expects). */
function watchErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error" && !m.text().includes("404")) errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("response", (r) => {
    if (r.url().includes("/api/") && r.status() >= 500) errors.push(`${r.status()} ${r.url()}`);
  });
  return errors;
}

test("overview summarises every stage of both datasets and links into the views", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/");
  await expect(page.getByText("ready", { exact: true })).toBeVisible();
  for (const ds of DATASETS) {
    const card = page.getByTestId(`overview-${ds}`);
    await expect(card.getByText(/\d[\d,]* events, \d[\d,]* templates/)).toBeVisible();
    await expect(card.getByText(/from the label-free detectors/)).toBeVisible();
    await expect(card.getByText(/\d+ incidents \(/)).toBeVisible();
    await expect(card.getByText(/warnings from [\d,]+ forecasts/)).toBeVisible();
    await expect(card.getByText(/incidents with a supported hypothesis/)).toBeVisible();
    await expect(card.getByText("not run yet")).toHaveCount(0);
  }
  await page.getByTestId("overview-bgl").getByRole("link", { name: "Incidents" }).click();
  await expect(page).toHaveURL(/\/incidents\?ds=bgl$/);
  await expect(page.getByTestId("incidents-bgl")).toBeVisible();
  expect(errors).toEqual([]);
});

for (const ds of DATASETS) {
  for (const view of VIEWS) {
    test(`${view.path} renders ${ds} from the API without errors`, async ({ page }) => {
      const errors = watchErrors(page);
      await page.goto(`${view.path}?ds=${ds}`);
      await expect(page.getByTestId(`${view.testid}-${ds}`)).toBeVisible();
      await expect(page.getByRole("status")).toHaveCount(0); // every loading state resolved
      await expect(page.getByRole("alert")).toHaveCount(0);
      expect(errors).toEqual([]);
    });
  }
}

test("datasets view shows ingestion statistics for both datasets", async ({ page }) => {
  await page.goto("/datasets");
  await expect(page.getByText("ingested", { exact: true })).toHaveCount(2);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("dataset tabs switch the view and keep the choice in the URL", async ({ page }) => {
  await page.goto("/anomalies?ds=openstack");
  await expect(page.getByTestId("anomalies-openstack")).toBeVisible();
  await page.getByRole("tab", { name: /BlueGene/ }).click();
  await expect(page).toHaveURL(/ds=bgl/);
  await expect(page.getByTestId("anomalies-bgl")).toBeVisible();
  await page.reload();
  await expect(page.getByTestId("anomalies-bgl")).toBeVisible();
});

test("an incident opens its evidence graph", async ({ page }) => {
  await page.goto("/incidents?ds=openstack");
  const list = page.getByTestId("incident-list");
  await list.getByRole("button").first().click();
  const graph = page.getByTestId("evidence-graph");
  await expect(graph.locator("canvas").first()).toBeVisible(); // Cytoscape drew it
  await graph.getByRole("button", { name: "Show as table" }).click();
  await expect(page.getByTestId("graph-table").getByRole("row")).not.toHaveCount(0);
});

test("an incident's timeline replays what was known at each moment", async ({ page }) => {
  await page.goto("/incidents?ds=bgl");
  await page.getByTestId("incident-list").getByRole("button").first().click();
  const tl = page.getByTestId("incident-timeline");
  await expect(tl.getByText("Timeline and replay")).toBeVisible();
  await expect(tl.getByTestId("recovery")).toContainText("Expected time to clear");
  const slider = tl.getByLabel("Replay time");
  if (await slider.count()) {
    await slider.fill("0");
    await expect(tl.getByTestId("replay-clock")).toContainText("known at");
  }
});

test("the agents page shows the graph and a finished run for each dataset", async ({ page }) => {
  const errors = watchErrors(page);
  for (const ds of DATASETS) {
    await page.goto(`/agents?ds=${ds}`);
    const list = page.getByTestId("agent-list");
    await expect(list.locator("[data-agent]")).toHaveCount(7);
    await expect(list.locator('[data-agent="evaluator"]')).toContainText("reads labels · runs last");
    await expect(list.locator('[data-agent="root_cause_analyst"]')).toContainText("ok ·");
    await expect(page.getByTestId("agent-run")).toContainText("with the evaluator");
  }
  expect(errors).toEqual([]);
});

test("root cause shows ranked hypotheses, ruled-out alternatives and the evaluation", async ({ page }) => {
  await page.goto("/root-cause?ds=openstack");
  await page.getByTestId("rca-list").getByRole("button").first().click();
  const detail = page.getByTestId("rca-detail");
  await expect(detail).toBeVisible();
  await expect(detail.getByTestId("considered")).toBeVisible();
  await expect(page.getByTestId("rca-evaluation")).toBeVisible();
});

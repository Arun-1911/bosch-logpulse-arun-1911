import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

const health = { status: "ok", version: "0.1.0", database: "ready", schema_version: 7, detail: null };
const dataset = {
  dataset_id: "bgl",
  name: "BlueGene/L (LogHub)",
  domain: "HPC",
  description: "d",
  label_semantics: "alerts",
  raw_available: true,
  ingested: true,
  event_count: 4747963,
};
const routes: Record<string, unknown> = {
  "/api/health": health,
  "/api/datasets": [dataset],
  "/api/datasets/bgl/overview": {
    events: 4747963,
    template_count: 1234,
    first_ts: "2005-06-03T15:42:50",
    last_ts: "2006-01-04T08:00:05",
  },
  "/api/datasets/bgl/detection-run": {
    detectors: [
      { detector: "template_burst", is_baseline: false, anomalies: 30 },
      { detector: "new_template", is_baseline: false, anomalies: 12 },
      { detector: "error_baseline", is_baseline: true, anomalies: 999 },
    ],
  },
  "/api/datasets/bgl/correlation-run": { incidents: 17, multi_anomaly_incidents: 5 },
  "/api/datasets/bgl/prediction-run": { warnings: 8, forecasts: 3000 },
};

function mockApi() {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    const hit = url in routes;
    return new Response(JSON.stringify(hit ? routes[url] : { detail: "No root-cause run" }), {
      status: hit ? 200 : 404,
      headers: { "Content-Type": "application/json" },
    });
  });
}

afterEach(() => vi.restoreAllMocks());

describe("OverviewPage", () => {
  it("summarises each pipeline stage and names the command for a stage not run yet", async () => {
    mockApi();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const card = await screen.findByTestId("overview-bgl");
    expect(await within(card).findByText(/4,747,963 events, 1,234 templates/)).toBeInTheDocument();
    // Baseline detectors are not counted as findings.
    expect(await within(card).findByText("42 from the label-free detectors")).toBeInTheDocument();
    expect(await within(card).findByText(/17 incidents \(5 with several anomalies\)/)).toBeInTheDocument();
    expect(await within(card).findByText("logpulse rca bgl")).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Incidents" })).toHaveAttribute("href", "/incidents?ds=bgl");
  });
});

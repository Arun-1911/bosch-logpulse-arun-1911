import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { riskLine } from "../components/prediction/RiskChart";

// ECharts needs a real canvas; the chart itself is checked in the browser.
vi.mock("../components/prediction/RiskChart", async (orig) => ({
  ...(await orig<typeof import("../components/prediction/RiskChart")>()),
  RiskChart: ({ series }: { series: { points: unknown[] } }) => (
    <div data-testid="risk-chart">{series.points.length} hours</div>
  ),
}));

const bgl = {
  dataset_id: "bgl",
  name: "BlueGene/L (LogHub)",
  domain: "HPC",
  description: "d",
  label_semantics: "alerts",
  raw_available: true,
  ingested: true,
  event_count: 100,
};
const openstack = {
  ...bgl,
  dataset_id: "openstack",
  name: "OpenStack (LogHub)",
  label_semantics: "instances",
};
const run = {
  dataset_id: "bgl",
  generated_at: "2026-12-07T10:00:00Z",
  config_hash: "5c2b338c755d",
  config: { warning_risk_index: 90 },
  method:
    "Rolling origin on an hourly grid: a logistic regression is refitted every 24 h.",
  target_definition: "Onset of severe activity in the next hour.",
  horizon_s: 3600,
  forecasts: 3450,
  first_forecast_at: "2005-06-13T15:00:00",
  retrains: 201,
  warnings: 258,
  target_events: 479,
  base_rate: 0.0931,
  precursors: [
    {
      template_id: "T349",
      template: "ciod: LOGIN chdir(<*>) failed",
      present: 7,
      followed: 5,
      relative_risk: 5.4,
      p_value: 0.0001,
      q_value: 0.004,
      evidence: [],
    },
    {
      template_id: "T7",
      template: "always before",
      present: 6,
      followed: 6,
      relative_risk: null,
      p_value: 0.00001,
      q_value: 0.0004,
      evidence: [],
    },
  ],
  notes: ["Precursors are a retrospective screen."],
  duration_s: 16.5,
};
const forecast = {
  dataset_id: "bgl",
  scope: "system",
  scope_id: "BGL",
  issued_at: "2005-06-14T03:00:00",
  horizon_s: 3600,
  target: "t",
  score: 1.2,
  risk_index: 96.4,
  warning: true,
  drivers: [
    { feature: "T349 now", template_id: "T349", value: 2, contribution: 0.8 },
    { feature: "errors_now", template_id: null, value: 0, contribution: -0.3 },
  ],
  evidence: [{ kind: "template", ref: "T349", note: "T349 now: 2 lines" }],
};
const score = (o: Record<string, unknown>) => ({
  method: "model, risk index >= 90",
  threshold: 90,
  against: "labels",
  segment: "BGL.log",
  labelled: true,
  forecasts: 3450,
  warnings: 258,
  precision: { k: 27, n: 258, value: 0.1047, ci95: { low: 0.07, high: 0.148 } },
  recall: { k: 27, n: 511, value: 0.0528, ci95: { low: 0.035, high: 0.076 } },
  base_rate: 0.112,
  lift: 0.935,
  warnings_per_day: 1.26,
  median_lead_s: 1886,
  lead_quartiles_s: [900, 1886, 2800],
  ...o,
});
const evaluation = {
  dataset_id: "bgl",
  generated_at: "2026-12-07T10:00:00Z",
  prediction_config_hash: "5c2b338c755d",
  scores: [
    score({}),
    score({
      method: "baseline: severe activity in the last hour",
      threshold: null,
      lift: 1.045,
    }),
    score({
      against: "derived_target",
      lift: 1.75,
      median_lead_s: null,
      lead_quartiles_s: [],
    }),
  ],
  notes: ["Thresholds 80, 90 and 95 were all fixed in advance."],
};
const risk = {
  dataset_id: "bgl",
  warning_threshold: 90,
  points: [
    { issued_at: "2005-06-14T01:00:00", risk_index: null, warning: false },
    { issued_at: "2005-06-14T02:00:00", risk_index: 40, warning: false },
    { issued_at: "2005-06-14T05:00:00", risk_index: 96.4, warning: true },
  ],
};
const osRun = {
  ...run,
  dataset_id: "openstack",
  horizon_s: null,
  retrains: 0,
  forecasts: 6,
  warnings: 6,
  target_events: 5,
  base_rate: 0.0025,
  precursors: [],
  method: "In-build early warning.",
};
const osForecast = {
  ...forecast,
  dataset_id: "openstack",
  scope: "session",
  scope_id: "544fd51c-4edc-4780",
  horizon_s: null,
  risk_index: null,
  score: 9.1,
  drivers: [
    {
      feature: "spawn_observed_s",
      template_id: null,
      value: 19.2,
      contribution: 0,
    },
  ],
  evidence: [
    {
      kind: "anomaly",
      ref: "a:1",
      note: "Slow VM build phase: instance 544fd51c",
    },
  ],
};

function mockApi(overrides: Record<string, [number, unknown]> = {}) {
  const routes: [string, [number, unknown]][] = [
    ["bgl/prediction-run", [200, run]],
    ["bgl/forecasts", [200, { total: 258, items: [forecast] }]],
    ["bgl/risk", [200, risk]],
    ["bgl/evaluation/prediction", [200, evaluation]],
    ["openstack/prediction-run", [200, osRun]],
    ["openstack/forecasts", [200, { total: 1, items: [osForecast] }]],
    [
      "openstack/evaluation/prediction",
      [
        200,
        {
          ...evaluation,
          scores: [score({ segment: "openstack_abnormal.log" })],
        },
      ],
    ],
    ["=/api/datasets", [200, [openstack, bgl]]],
  ];
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    const matches = ([k]: [string, unknown]) =>
      k.startsWith("=") ? url === k.slice(1) : url.includes(k);
    const hit = Object.entries(overrides).find(matches) ?? routes.find(matches);
    const [status, body] = hit ? hit[1] : [404, { detail: "no route" }];
    return new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
}

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/risk"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function openBgl() {
  fireEvent.click(await screen.findByRole("tab", { name: /BlueGene/ }));
  return screen.findByTestId("prediction-bgl");
}

afterEach(() => vi.restoreAllMocks());

describe("PredictionPage", () => {
  it("states the target, method and that the risk index is not a probability", async () => {
    mockApi();
    renderPage();
    await openBgl();
    expect(screen.getByText(/Onset of severe activity/)).toBeInTheDocument();
    expect(screen.getByText(/not a probability/)).toBeInTheDocument();
    expect(screen.getByText("201 model fits")).toBeInTheDocument();
    expect(screen.getByText("base rate 9.31%")).toBeInTheDocument();
    expect(await screen.findByTestId("risk-chart")).toHaveTextContent(
      "3 hours",
    );
  });

  it("lists warnings with their positive drivers and evidence", async () => {
    mockApi();
    renderPage();
    await openBgl();
    const table = await screen.findByTestId("warnings-table");
    expect(within(table).getByText("96.4")).toBeInTheDocument();
    expect(
      within(table).getByText(/T349 now = 2/),
    ).toBeInTheDocument();
    expect(within(table).queryByText(/errors now/)).not.toBeInTheDocument(); // negative contribution
    expect(within(table).getByText("T349 now: 2 lines")).toBeInTheDocument();
    expect(screen.getByText(/1–20 of 258/)).toBeInTheDocument();
  });

  it("marks precursors as retrospective and shows unbounded relative risk", async () => {
    mockApi();
    renderPage();
    await openBgl();
    expect(
      screen.getByText(/the forecasts above never used it/),
    ).toBeInTheDocument();
    const table = screen.getByTestId("precursor-table");
    expect(within(table).getByText("5.4×")).toBeInTheDocument();
    expect(within(table).getByText("unbounded")).toBeInTheDocument();
  });

  it("shows the evaluation against labels and the derived target, with the baseline marked", async () => {
    mockApi();
    renderPage();
    await openBgl();
    const ev = await screen.findByTestId("prediction-evaluation");
    expect(within(ev).getByText("Against the labels")).toBeInTheDocument();
    expect(
      within(ev).getByText(/Against the derived target/),
    ).toBeInTheDocument();
    expect(within(ev).getByText("baseline")).toBeInTheDocument();
    expect(within(ev).getAllByText("27/258 = 0.10 [0.07–0.15]").length).toBe(3);
    expect(within(ev).getByText("0.94×")).toBeInTheDocument();
    expect(within(ev).getAllByText(/31.4 min/).length).toBe(2);
  });

  it("shows OpenStack early warnings per VM build without a risk chart", async () => {
    mockApi();
    renderPage();
    await screen.findByTestId("prediction-openstack");
    expect(screen.queryByTestId("risk-chart")).not.toBeInTheDocument();
    expect(screen.queryByTestId("precursor-table")).not.toBeInTheDocument();
    const table = await screen.findByTestId("warnings-table");
    expect(within(table).getByText("544fd51c")).toBeInTheDocument();
    expect(
      within(table).getByText(/spawn observed s = 19.2 s/),
    ).toBeInTheDocument();
  });

  it("explains how to create forecasts when none exist", async () => {
    mockApi({
      "openstack/prediction-run": [
        404,
        {
          detail:
            "No forecasts for 'openstack'. Run: logpulse predict openstack",
        },
      ],
    });
    renderPage();
    expect(await screen.findByText("No forecasts yet")).toBeInTheDocument();
    expect(screen.getByText(/logpulse predict openstack/)).toBeInTheDocument();
  });
});

describe("riskLine", () => {
  it("breaks the line across collection gaps", () => {
    expect(riskLine(risk)).toEqual([
      ["2005-06-14T01:00:00", null],
      ["2005-06-14T02:00:00", 40],
      ["2005-06-14T05:00:00", null],
      ["2005-06-14T05:00:00", 96.4],
    ]);
  });
});

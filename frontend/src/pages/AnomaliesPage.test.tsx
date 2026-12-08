import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

const dataset = {
  dataset_id: "openstack", name: "OpenStack (LogHub)", domain: "Cloud", description: "d", label_semantics: "instances",
  raw_available: true, ingested: true, event_count: 100,
};
const detectors = [
  { detector: "lifecycle_phase_timing", unit_type: "session", is_baseline: false, anomalies: 1, description: "Early warning: a phase ran long." },
  { detector: "baseline_error_level", unit_type: "session", is_baseline: true, anomalies: 3, description: "Baseline for comparison." },
];
const run = {
  dataset_id: "openstack", generated_at: "2026-12-07T10:00:00Z", config_hash: "6b392036acbf", config: {},
  template_config_hash: "abc", warmup: "first 50 builds", warmup_end: "2017-05-14T20:14:00", units_scored: { session: 60 },
  detectors, duration_s: 1.2,
};
const anomaly = {
  anomaly_id: "lifecycle_phase_timing:i-1", dataset_id: "openstack", detector: "lifecycle_phase_timing", unit_type: "session",
  unit_id: "i-1", start_ts: "2017-05-14T19:00:00", end_ts: "2017-05-14T19:00:35", score: 9.2, threshold: 3.5,
  severity: "critical", title: "Slow boot phase", summary: "boot ran 28.0 s; threshold 15.1 s", service: "nova-compute",
  component: null, detected_at: "2017-05-14T19:00:16", metrics: { boot_observed_s: 28, lead_s: 19.1 },
  evidence: [{ kind: "session", ref: "i-1", note: "VM lifecycle" }, { kind: "event", ref: "7", note: "supporting log line" }],
};
const detail = {
  anomaly,
  events: [{ event_seq: 7, ts: "2017-05-14T19:00:00.6", level: "INFO", component: "nova.virt", source_file: "a.log", line_no: 8, message: "Creating image" }],
};
const evaluation = {
  dataset_id: "openstack", generated_at: "2026-12-07T10:00:00Z", detection_config_hash: "6b392036acbf", template_config_hash: "abc",
  protocols: { P1: "causal expanding baseline", P2: "fit on normal1" }, warmup_end: "2017-05-14T20:14:00",
  scores: [
    {
      protocol: "P1", detector: "lifecycle_phase_timing", unit_type: "session", segment: "abnormal", labelled: true, n_units: 10,
      positives: 4, flagged: 5, tp: 4, fp: 1, fn: 0,
      precision: { k: 4, n: 5, value: 0.8, ci95: { low: 0.284, high: 0.995 } },
      recall: { k: 4, n: 4, value: 1, ci95: { low: 0.398, high: 1 } }, f1: 0.889,
      alert_rate: { k: 1, n: 6, value: 0.1667, ci95: null }, median_lead_s: 21.3, recall_at_checkpoint: { by_vm_started: 1 }, episode_recall: null,
    },
    {
      protocol: "P1", detector: "lifecycle_phase_timing", unit_type: "session", segment: "normal2", labelled: false, n_units: 1313,
      positives: 0, flagged: 0, tp: 0, fp: 0, fn: 0, precision: null, recall: null, f1: null,
      alert_rate: { k: 0, n: 1313, value: 0, ci95: { low: 0, high: 0.0028 } }, median_lead_s: null, recall_at_checkpoint: {}, episode_recall: null,
    },
  ],
  labelled_units: [{ unit_id: "i-1", segment: "abnormal", scored: true, derived: { boot_s: 28 }, detections: { lifecycle_phase_timing: { score: 9.2, lead_s: 19.1 } } }],
  unlabelled_findings: [],
  false_positives: [
    {
      detector: "lifecycle_phase_timing", segment: "abnormal", unit_id: "d7d68893-0000-0000-0000-000000000000",
      detected_at: "2017-05-14T20:00:00", title: "Slow VM build phase", summary: "'boot' phase took 19.81s",
      templates: [], adjacent_to_positive: null,
    },
  ],
  notes: ["Only 4 labelled instances: intervals are wide."],
};

function mockApi(overrides: Record<string, [number, unknown]> = {}) {
  const routes: [string, [number, unknown]][] = [
    ["/detection-run", [200, run]],
    ["/anomalies/lifecycle_phase_timing%3Ai-1", [200, detail]],
    ["/anomalies?", [200, { total: 1, items: [anomaly] }]],
    ["/evaluation/detection", [200, evaluation]],
    ["=/api/datasets", [200, [dataset]]],
  ];
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    const matches = ([k]: [string, unknown]) => (k.startsWith("=") ? url === k.slice(1) : url.includes(k));
    const hit = Object.entries(overrides).find(matches) ?? routes.find(matches);
    const [status, body] = hit ? hit[1] : [404, { detail: "no route" }];
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  });
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/anomalies"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("AnomaliesPage", () => {
  it("shows detectors with the baseline marked and the run facts", async () => {
    mockApi();
    renderPage();
    const cards = await screen.findByTestId("detector-cards");
    expect(within(cards).getByText("baseline for comparison")).toBeInTheDocument();
    expect(screen.getByText("6b392036acbf")).toBeInTheDocument();
    expect(screen.getByText("sessions scored")).toBeInTheDocument();
  });

  it("lists anomalies without baselines by default and passes filters to the API", async () => {
    const spy = mockApi();
    renderPage();
    expect(await screen.findByText("Slow boot phase")).toBeInTheDocument();
    const urls = () => spy.mock.calls.map(([u]) => String(u)).filter((u) => u.includes("/anomalies?"));
    expect(urls()[0]).toContain("include_baselines=false");
    fireEvent.change(screen.getByLabelText("Severity"), { target: { value: "critical" } });
    fireEvent.change(screen.getByLabelText("Sort"), { target: { value: "score" } });
    await vi.waitFor(() => expect(urls().at(-1)).toMatch(/severity=critical.*sort=score|sort=score.*severity=critical/));
    fireEvent.click(screen.getByRole("button", { name: /baseline error level/i }));
    await vi.waitFor(() => expect(urls().at(-1)).toContain("detector=baseline_error_level"));
    expect(urls().at(-1)).toContain("include_baselines=true");
  });

  it("opens an anomaly with its metrics and evidence lines", async () => {
    mockApi();
    renderPage();
    fireEvent.click(await screen.findByText("Slow boot phase"));
    const panel = await screen.findByTestId("anomaly-detail");
    expect(within(panel).getByText("Creating image")).toBeInTheDocument();
    expect(within(panel).getByText("19.10 s")).toBeInTheDocument();
    expect(within(panel).getByText(/not a probability/)).toBeInTheDocument();
  });

  it("shows evaluation with confidence intervals and unlabelled alert rates", async () => {
    mockApi();
    renderPage();
    const table = await screen.findByTestId("detector-scores");
    expect(within(table).getByText("4/4 = 1.00 [0.40–1.00]")).toBeInTheDocument();
    expect(within(table).getByText("4/5 = 0.80 [0.28–0.99]")).toBeInTheDocument();
    expect(within(table).getByText("0.0 (0/1313)")).toBeInTheDocument();
    expect(within(table).getByText("no labels")).toBeInTheDocument();
    expect(screen.getByText(/intervals are wide/)).toBeInTheDocument();
    expect(within(screen.getByTestId("labelled-units")).getByText(/19\.1 s/)).toBeInTheDocument();
    const fps = screen.getByTestId("false-positives");
    expect(fps).toHaveTextContent("False positives against the labels (1:");
    expect(within(fps).getByText("d7d68893")).toBeInTheDocument();
    expect(within(fps).getByText("'boot' phase took 19.81s")).toBeInTheDocument();
  });

  it("explains how to run detection when it has not run", async () => {
    mockApi({ "/detection-run": [404, { detail: "Run `logpulse detect openstack` first." }] });
    renderPage();
    expect(await screen.findByText("Detection has not run yet")).toBeInTheDocument();
    expect(screen.getByText(/logpulse detect openstack/)).toBeInTheDocument();
  });

  it("explains when the evaluation is missing", async () => {
    mockApi({ "/evaluation/detection": [404, { detail: "Run `logpulse evaluate-detection openstack`." }] });
    renderPage();
    expect(await screen.findByText("Not evaluated yet")).toBeInTheDocument();
  });
});

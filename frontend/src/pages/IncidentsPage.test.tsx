import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

// Cytoscape needs a real canvas; the graph itself is checked in the browser.
const cyCalls: unknown[] = [];
vi.mock("cytoscape", () => ({
  default: (opts: unknown) => {
    cyCalls.push(opts);
    return { on: () => undefined, destroy: () => undefined };
  },
}));

const dataset = {
  dataset_id: "openstack", name: "OpenStack (LogHub)", domain: "Cloud", description: "d", label_semantics: "instances",
  raw_available: true, ingested: true, event_count: 100,
};
const run = {
  dataset_id: "openstack", generated_at: "2026-12-07T10:00:00Z", config_hash: "4bf4875c9682", config: {},
  detection_config_hash: "6b392036acbf", method: "Anomalies are linked when they share a VM session.",
  anomalies_grouped: 17, baseline_anomalies_excluded: 10, comparison_anomalies_excluded: 0, incidents: 9, multi_anomaly_incidents: 4,
  basis_counts: { same_session: 6, same_service: 8, temporal_proximity: 8 },
  hub_keys_excluded: { "req-3ea4052c": 2066 }, duration_s: 1.4,
};
const anomaly = (id: string, title: string) => ({
  anomaly_id: id, dataset_id: "openstack", detector: "lifecycle_phase_timing", unit_type: "session", unit_id: id,
  start_ts: "2017-05-14T21:07:37", end_ts: "2017-05-14T21:08:42", score: 9, threshold: 3.5, severity: "critical",
  title, summary: "", service: "nova-compute", component: null, detected_at: "2017-05-14T21:07:53", metrics: {}, evidence: [],
});
const incident = {
  incident_id: "INC-0003", dataset_id: "openstack", start_ts: "2017-05-14T21:07:37", end_ts: "2017-05-14T21:09:33",
  severity: "critical", title: "Slow VM build: 2 instances", summary: "4 anomalies linked by same service.",
  anomaly_ids: ["a:1", "a:2"], services: ["nova-compute"], components: [],
  correlation_basis: ["same_service", "temporal_proximity"],
  evidence: [{ kind: "anomaly", ref: "a:1", note: "" }], detected_at: "2017-05-14T21:07:53",
  links: [{ source: "a:1", target: "a:2", basis: ["temporal_proximity", "same_service"], note: "" }],
};
const single = { ...incident, incident_id: "INC-0001", severity: "low", title: "Unusual VM lifecycle: instance 13303fd6", anomaly_ids: ["a:3"], correlation_basis: [], links: [] };
const detail = {
  incident,
  anomalies: [anomaly("a:1", "Slow VM build phase: instance 544fd51c"), anomaly("a:2", "Slow VM build phase: instance ae651dff")],
  graph: {
    nodes: [
      { id: "incident:INC-0003", kind: "incident", label: "Slow VM build: 2 instances", detail: "" },
      { id: "anomaly:a:1", kind: "anomaly", label: "Slow VM build phase: instance 544fd51c", detail: "" },
      { id: "anomaly:a:2", kind: "anomaly", label: "Slow VM build phase: instance ae651dff", detail: "" },
      { id: "session:s1", kind: "session", label: "VM 544fd51c", detail: "" },
    ],
    edges: [
      { source: "incident:INC-0003", target: "anomaly:a:1", relation: "contains", basis: [], note: "" },
      { source: "anomaly:a:1", target: "session:s1", relation: "about", basis: [], note: "" },
      { source: "anomaly:a:1", target: "anomaly:a:2", relation: "correlated_with", basis: ["temporal_proximity", "same_service"], note: "" },
    ],
    truncated: false,
    caveat: "Edges show shared identifiers: correlation, not causation.",
  },
};
const evaluation = {
  dataset_id: "openstack", generated_at: "2026-12-07T10:00:00Z", correlation_config_hash: "4bf4875c9682",
  scores: [
    {
      segment: "openstack_abnormal.log", labelled: true, anomalies: 12, incidents: 5, reduction: 2.4,
      incident_precision: { k: 3, n: 5, value: 0.6, ci95: { low: 0.1466, high: 0.9473 } },
      positive_coverage: { k: 4, n: 4, value: 1, ci95: { low: 0.3976, high: 1 } }, incidents_per_covered_positive: 0.75,
    },
    { segment: "openstack_normal1.log", labelled: false, anomalies: 5, incidents: 4, reduction: 1.25, incident_precision: null, positive_coverage: null, incidents_per_covered_positive: null },
  ],
  positive_incidents: { "544fd51c-4edc": "INC-0003" },
  notes: ["Labels exist only for VM instances in the abnormal slice."],
};

function mockApi(overrides: Record<string, [number, unknown]> = {}) {
  const routes: [string, [number, unknown]][] = [
    ["/correlation-run", [200, run]],
    ["/incidents/INC-0003", [200, detail]],
    ["/incidents/INC-0001", [200, { ...detail, incident: single }]],
    ["/incidents?", [200, { total: 2, items: [incident, single] }]],
    ["/evaluation/correlation", [200, evaluation]],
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
      <MemoryRouter initialEntries={["/incidents"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
  cyCalls.length = 0;
});

describe("IncidentsPage", () => {
  it("shows how incidents were built, including excluded hub keys", async () => {
    mockApi();
    renderPage();
    expect(await screen.findByText(/Anomalies are linked when/)).toBeInTheDocument();
    expect(screen.getByText(/req-3ea4052c \(2,066 sessions\)/)).toBeInTheDocument();
    expect(screen.getByText("10 baseline findings not grouped")).toBeInTheDocument();
  });

  it("says how many comparison-detector anomalies were left ungrouped", async () => {
    mockApi({ "/correlation-run": [200, { ...run, comparison_anomalies_excluded: 191 }] });
    renderPage();
    expect(
      await screen.findByText("10 baseline findings and 191 comparison-detector anomalies not grouped"),
    ).toBeInTheDocument();
  });

  it("opens the first incident with its links, members and graph", async () => {
    mockApi();
    renderPage();
    const panel = await screen.findByTestId("incident-detail");
    expect(within(panel).getAllByText("Slow VM build phase: instance 544fd51c").length).toBeGreaterThan(0);
    expect(within(screen.getByTestId("incident-links")).getByText("temporal proximity + same service")).toBeInTheDocument();
    expect(within(panel).getByText(/correlation, not causation/)).toBeInTheDocument();
    await vi.waitFor(() => expect(cyCalls.length).toBeGreaterThan(0));
    const opts = cyCalls.at(-1) as { elements: unknown[] };
    expect(opts.elements).toHaveLength(7); // 4 nodes + 3 edges
  });

  it("offers a table view of the graph", async () => {
    mockApi();
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Show as table" }));
    const table = screen.getByTestId("graph-table");
    expect(within(table).getByText("correlated with")).toBeInTheDocument();
    expect(within(table).getByText("VM 544fd51c")).toBeInTheDocument();
  });

  it("selects another incident and filters by basis", async () => {
    const spy = mockApi();
    renderPage();
    fireEvent.click(await screen.findByText("Unusual VM lifecycle: instance 13303fd6"));
    expect(await screen.findByText("nothing (single anomaly)")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Correlated by"), { target: { value: "same_session" } });
    fireEvent.click(screen.getByLabelText(/several anomalies/));
    const urls = () => spy.mock.calls.map(([u]) => String(u)).filter((u) => u.includes("/incidents?"));
    await vi.waitFor(() => expect(urls().at(-1)).toMatch(/basis=same_session.*min_anomalies=2/));
  });

  it("shows the evaluation with intervals", async () => {
    mockApi();
    renderPage();
    const ev = await screen.findByTestId("correlation-evaluation");
    expect(within(ev).getByText("3/5 = 0.60 [0.15–0.95]")).toBeInTheDocument();
    expect(within(ev).getByText("4/4 = 1.00 [0.40–1.00]")).toBeInTheDocument();
    expect(within(screen.getByTestId("positive-incidents")).getByText(/INC-0003/)).toBeInTheDocument();
  });

  it("explains how to build incidents when none exist", async () => {
    mockApi({ "/correlation-run": [404, { detail: "No incidents for 'openstack'. Run: logpulse correlate openstack" }] });
    renderPage();
    expect(await screen.findByText("Incidents have not been built yet")).toBeInTheDocument();
    expect(screen.getByText(/logpulse correlate openstack/)).toBeInTheDocument();
  });
});

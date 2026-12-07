import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

const dataset = {
  dataset_id: "openstack",
  name: "OpenStack (LogHub)",
  domain: "Cloud",
  description: "d",
  label_semantics: "instances",
  raw_available: true,
  ingested: true,
  event_count: 100,
};
const run = {
  dataset_id: "openstack",
  generated_at: "2026-12-07T10:00:00Z",
  config_hash: "15568c9e189c",
  config: {},
  playbook_hash: "28dce080cbe3",
  correlation_config_hash: "4bf4875c9682",
  method:
    "For each incident, candidate explanations are tested against data from before it.",
  incidents: 9,
  explained: 4,
  top_kinds: { phase_delay: 3, collection_gap: 1 },
  recommendations: 10,
  playbook_hits: { "OS-BOOT-1": 4, "GAP-1": 1 },
  notes: ["Support grading note."],
  duration_s: 0.6,
};
const boot = {
  hypothesis_id: "INC-0003/H1",
  rank: 1,
  kind: "phase_delay",
  statement:
    "The boot phase overran in 2 of 2 builds: 22.4-34.6 s against a typical 13.1 s",
  subject: "boot",
  detail: "'Creating image' to 'VM Started'",
  component: "nova.virt.libvirt.driver",
  location: null,
  support: "strong",
  p_value: 2.4e-238,
  score: 237.6,
  weight: 1,
  first_seen: "2017-05-14T21:07:53",
  earliest: false,
  metrics: {},
  evidence: [
    {
      kind: "session",
      ref: "544fd51c-4edc",
      note: "boot took 34.6 s (z 33.0)",
    },
  ],
  caveat: "Normal-tail p from a robust z is an approximation.",
};
const ruledOut = {
  ...boot,
  hypothesis_id: "INC-0003/H2",
  rank: null,
  kind: "contention",
  support: "not_supported",
  p_value: 1,
  score: null,
  weight: null,
  statement: "0 other builds overlapped 544fd51c, not unusual",
  caveat: "",
};
const analysis = {
  incident_id: "INC-0003",
  dataset_id: "openstack",
  start_ts: "2017-05-14T21:07:37",
  end_ts: "2017-05-14T21:09:33",
  severity: "critical",
  title: "Slow VM build: 2 instances",
  summary: "First place to look: the boot phase.",
  explained: true,
  hypotheses: [boot],
  considered: [ruledOut],
  templates_tested: 37,
  baseline_bins: 88,
  caveats: ["Hypotheses are associations in the logs around the incident."],
};
const unexplained = {
  ...analysis,
  incident_id: "INC-0007",
  severity: "high",
  title: "New log templates: T44",
  explained: false,
  hypotheses: [],
  considered: [],
  summary: "Nothing beyond the detected anomaly is supported by the logs.",
};
const rec = {
  recommendation_id: "INC-0003/R1",
  dataset_id: "openstack",
  kind: "corrective",
  title: "Check image creation and domain start on the compute host",
  rationale: "The boot phase covers image creation.",
  actions: ["Compare 'Creating image' to 'VM Started' for 544fd51c"],
  triggered_by: [
    { kind: "incident", ref: "INC-0003", note: "Slow VM build" },
    boot.evidence[0],
  ],
  incident_id: "INC-0003",
  hypothesis_id: "INC-0003/H1",
  playbook_id: "OS-BOOT-1",
  priority: "high",
  matched_on: "hypothesis 1",
};
const evaluation = {
  dataset_id: "openstack",
  generated_at: "2026-12-07T10:00:00Z",
  rca_config_hash: "15568c9e189c",
  scores: [],
  checks: {
    "544fd51c-4edc":
      "INC-0003: The boot phase overran in 2 of 2 builds (strong)",
  },
  notes: [
    "OpenStack labels name 4 anomalous instances but not the injected fault.",
  ],
};
const bglEval = {
  ...evaluation,
  dataset_id: "bgl",
  checks: {},
  scores: [
    {
      method: "root-cause analysis, first-ranked hypothesis",
      top_k: 1,
      incidents: 96,
      hits: { k: 22, n: 96, value: 0.229, ci95: { low: 0.15, high: 0.33 } },
    },
    {
      method: "baseline: most frequent ERROR/CRITICAL template in the window",
      top_k: 1,
      incidents: 96,
      hits: { k: 49, n: 96, value: 0.51, ci95: { low: 0.41, high: 0.61 } },
    },
  ],
};
const summary = {
  playbook_id: "OS-BOOT-1",
  kind: "corrective",
  title: rec.title,
  rationale: rec.rationale,
  priority: "high",
  incidents: 3,
  incident_ids: ["INC-0003", "INC-0004", "INC-0005"],
  example: rec,
};

function mockApi(overrides: Record<string, [number, unknown]> = {}) {
  const routes: [string, [number, unknown]][] = [
    ["/rca-run", [200, run]],
    ["/root-causes/INC-0003", [200, { analysis, recommendations: [rec] }]],
    [
      "/root-causes/INC-0007",
      [200, { analysis: unexplained, recommendations: [] }],
    ],
    ["/root-causes?", [200, { total: 2, items: [analysis, unexplained] }]],
    ["/recommendations", [200, [summary]]],
    ["bgl/evaluation/rca", [200, bglEval]],
    ["/evaluation/rca", [200, evaluation]],
    [
      "=/api/datasets",
      [
        200,
        [
          dataset,
          { ...dataset, dataset_id: "bgl", name: "BlueGene/L (LogHub)" },
        ],
      ],
    ],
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

function renderAt(path: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("RootCausePage", () => {
  it("shows ranked hypotheses with support, p and share of the score", async () => {
    mockApi();
    renderAt("/root-cause");
    const detail = await screen.findByTestId("rca-detail");
    const h = within(detail).getAllByTestId("hypothesis")[0];
    expect(within(h).getByText("strong support")).toBeInTheDocument();
    expect(
      within(h).getByText(/p ≈ 2.4e-238 · 100% of the ranking score/),
    ).toBeInTheDocument();
    expect(
      within(detail).getByText("First place to look: the boot phase."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("4 with strong or moderate support"),
    ).toBeInTheDocument();
  });

  it("lists ruled-out alternatives and the recommendation acting on hypothesis 1", async () => {
    mockApi();
    renderAt("/root-cause");
    const detail = await screen.findByTestId("rca-detail");
    expect(
      within(screen.getByTestId("considered")).getByText(
        /0 other builds overlapped/,
      ),
    ).toBeInTheDocument();
    const r = within(detail).getByTestId("recommendation");
    expect(within(r).getByText("high priority")).toBeInTheDocument();
    expect(within(r).getByText(/Acts on hypothesis #1/)).toBeInTheDocument();
    expect(within(r).getByText("Evidence (2)")).toBeInTheDocument();
  });

  it("says so when an incident is unexplained", async () => {
    mockApi();
    renderAt("/root-cause?ds=openstack&incident=INC-0007");
    expect(
      await screen.findByText("None is supported by the logs."),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/No recommendation: no hypothesis is supported/),
    ).toBeInTheDocument();
  });

  it("filters by first-ranked kind", async () => {
    const spy = mockApi();
    renderAt("/root-cause");
    await screen.findByTestId("rca-list");
    fireEvent.change(screen.getByLabelText("First-ranked kind"), {
      target: { value: "collection_gap" },
    });
    fireEvent.click(screen.getByLabelText(/strong or moderate support/));
    const urls = () =>
      spy.mock.calls
        .map(([u]) => String(u))
        .filter((u) => u.includes("/root-causes?"));
    await vi.waitFor(() =>
      expect(urls().at(-1)).toMatch(
        /explained=true.*kind=collection_gap|kind=collection_gap.*explained=true/,
      ),
    );
  });

  it("lists OpenStack checks and BGL hit rates with the baseline marked", async () => {
    mockApi();
    renderAt("/root-cause");
    expect(
      within(await screen.findByTestId("rca-checks")).getByText("544fd51c"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /BlueGene/ }));
    const ev = await screen.findByTestId("rca-evaluation");
    await vi.waitFor(() =>
      expect(
        within(ev).getByText("22/96 = 0.23 [0.15–0.33]"),
      ).toBeInTheDocument(),
    );
    expect(within(ev).getByText("baseline")).toBeInTheDocument();
  });

  it("explains how to run the analysis when none exists", async () => {
    mockApi({
      "/rca-run": [
        404,
        {
          detail:
            "No root-cause analysis for 'openstack'. Run: logpulse rca openstack",
        },
      ],
    });
    renderAt("/root-cause");
    expect(
      await screen.findByText("Root causes have not been analysed yet"),
    ).toBeInTheDocument();
    expect(screen.getByText(/logpulse rca openstack/)).toBeInTheDocument();
  });
});

describe("RecommendationsPage", () => {
  it("groups by playbook rule with incidents linking to their analysis", async () => {
    mockApi();
    renderAt("/recommendations");
    await screen.findByTestId("recommendations-openstack");
    // Card title plus the example recommendation inside it.
    expect(
      screen.getAllByText(
        "Check image creation and domain start on the compute host",
      ),
    ).toHaveLength(2);
    expect(
      screen.getByText(/3 incidents · rule OS-BOOT-1/),
    ).toBeInTheDocument();
    const link = within(screen.getByTestId("rec-incidents")).getByText(
      "INC-0004",
    );
    expect(link.getAttribute("href")).toBe(
      "/root-cause?ds=openstack&incident=INC-0004",
    );
  });
});

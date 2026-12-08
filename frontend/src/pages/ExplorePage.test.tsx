import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { App } from "../App";

// ECharts needs a canvas, which jsdom lacks; the chart itself is checked in the browser.
vi.mock("../components/explore/VolumeChart", () => ({
  VolumeChart: ({ series }: { series: { points: unknown[] } }) => <div data-testid="volume-chart">{series.points.length} bins</div>,
}));

const dataset = {
  dataset_id: "bgl", name: "BlueGene/L (LogHub)", domain: "HPC", description: "d", label_semantics: "alerts",
  raw_available: true, ingested: true, event_count: 11,
};
const template = {
  template_id: "T2", template: "data TLB error interrupt at <*>", event_count: 3, share: 0.27, first_seen_seq: 6,
  first_ts: "2005-06-03T11:00:00", last_ts: "2005-06-03T11:00:02", levels: { CRITICAL: 3 },
};
const overview = {
  dataset_id: "bgl", generated_at: "2026-12-07T10:00:00Z", events: 11, first_ts: "2005-06-03T10:00:00",
  last_ts: "2005-06-05T09:00:01", span_s: 169201, bin_seconds: 3600, active_bins: 3, total_bins: 48, error_share: 0.27,
  levels: { dimension: "level", distinct: 2, null_count: 0, items: [{ value: "INFO", count: 8 }, { value: "CRITICAL", count: 3 }] },
  distributions: [{ dimension: "component", distinct: 1, null_count: 0, items: [{ value: "KERNEL", count: 11 }] }],
  template_count: 3, singleton_templates: 0, templates_for_90pct: 3, top_templates: [template], rare_templates: [],
  sessions: [],
  largest_gaps: [{ before_seq: 8, after_seq: 9, start_ts: "2005-06-03T11:00:02", end_ts: "2005-06-05T09:00:00", seconds: 165598 }],
  notes: ["45 of 48 3600-second bins between the first and last event are empty: the log has collection gaps."],
};
const volume = {
  dataset_id: "bgl", bin_seconds: 3600, levels: ["CRITICAL", "INFO"],
  points: [
    { ts: "2005-06-03T10:00:00", counts: { INFO: 6 } },
    { ts: "2005-06-03T11:00:00", counts: { CRITICAL: 3 } },
    { ts: "2005-06-05T09:00:00", counts: { INFO: 2 } },
  ],
};
const evaluation = {
  dataset_id: "bgl", generated_at: "2026-12-07T10:00:00Z", config_name: "logpulse-bgl-v1", config_hash: "abc",
  annotated_lines: 2000, matched_lines: 2000,
  results: [{ variant: "corrected", mode: "in_situ", lines: 2000, ga: 0.9685, fga: 0.8444, reference_groups: 120, predicted_groups: 105, correct_groups: 95 }],
  errors: [{ kind: "merged", predicted: ["T125"], reference: ["program interrupt: illegal", "program interrupt: trap"], lines: 21 }],
  selection_note: "Not tuned on this sample.",
};
const detail = {
  template,
  samples: [{ event_seq: 6, ts: "2005-06-03T11:00:00", level: "CRITICAL", component: "KERNEL", source_file: "BGL.log", line_no: 7, message: "data TLB error interrupt at 0x0000" }],
  evidence: [{ kind: "event", ref: "6", note: "BGL.log:7" }],
};

function mockApi(overrides: Record<string, [number, unknown]> = {}) {
  const routes: [string, [number, unknown]][] = [
    ["/overview", [200, overview]],
    ["/volume", [200, volume]],
    ["/template-run", [200, { dataset_id: "bgl", config_name: "logpulse-bgl-v1", config_hash: "abc", config: {}, events_mined: 11, events_skipped: 0, template_count: 3, duration_s: 0.1, method: "Drain3, online." }]],
    ["/templates/T2", [200, detail]],
    ["/templates?", [200, { total: 1, items: [template] }]],
    ["/evaluation/templates", [200, evaluation]],
    ["=/api/datasets", [200, [dataset]]],
  ];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    const matches = ([k]: [string, unknown]) => (k.startsWith("=") ? url === k.slice(1) : url.includes(k));
    const hit = Object.entries(overrides).find(matches) ?? routes.find(matches);
    const [status, body] = hit ? hit[1] : [404, { detail: "no route" }];
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  });
}

function renderExplore() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/explore?ds=bgl"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Explore page", () => {
  it("shows overview facts, caveats, distributions and the volume chart", async () => {
    mockApi();
    renderExplore();
    const page = await screen.findByTestId("explore-bgl");
    expect(page).toHaveTextContent("2005-06-03 10:00:00");
    expect(page).toHaveTextContent("collection gaps");
    expect(screen.getByTestId("dist-level")).toHaveTextContent("CRITICAL");
    expect(screen.getByTestId("dist-component")).toHaveTextContent("KERNEL");
    expect(await screen.findByTestId("volume-chart")).toHaveTextContent("3 bins");
    expect(screen.getByText("This dataset has no session or request identifiers.")).toBeInTheDocument();
  });

  it("offers the volume data as a table", async () => {
    mockApi();
    renderExplore();
    fireEvent.click(await screen.findByText("Show busiest bins as a table"));
    const table = screen.getByTestId("busiest-bins");
    expect(table).toHaveTextContent("2005-06-03 10:00:00");
  });

  it("opens a template with its evidence events", async () => {
    mockApi();
    renderExplore();
    expect(await screen.findByTestId("templates-table")).toHaveTextContent("data TLB error interrupt at <*>");
    fireEvent.click(screen.getByRole("button", { name: "Show template T2" }));
    const panel = await screen.findByTestId("template-detail");
    expect(await screen.findByText("BGL.log:7")).toBeInTheDocument();
    expect(panel).toHaveTextContent("first 1 events");
  });

  it("shows template accuracy with the selection note and remaining errors", async () => {
    mockApi();
    renderExplore();
    const acc = await screen.findByTestId("template-accuracy");
    expect(acc).toHaveTextContent("0.969");
    expect(acc).toHaveTextContent("0.844");
    expect(acc).toHaveTextContent("Not tuned on this sample.");
    expect(acc).toHaveTextContent("program interrupt: trap");
  });

  it("explains how to analyse a dataset that has not been analysed", async () => {
    mockApi({ "/overview": [404, { detail: "Dataset 'bgl' has not been analysed yet. Run: logpulse analyse bgl" }] });
    renderExplore();
    expect(await screen.findByText("Not analysed yet")).toBeInTheDocument();
    expect(screen.getByText(/logpulse analyse bgl/)).toBeInTheDocument();
  });

  it("explains how to evaluate templates when no evaluation is stored", async () => {
    mockApi({ "/evaluation/templates": [404, { detail: "Run: logpulse fetch-annotations bgl" }] });
    renderExplore();
    expect(await screen.findByText("Template accuracy not evaluated")).toBeInTheDocument();
  });

  it("asks for ingestion when no dataset is ingested", async () => {
    mockApi({ "=/api/datasets": [200, [{ ...dataset, ingested: false }]] });
    renderExplore();
    expect(await screen.findByText("No dataset ingested yet")).toBeInTheDocument();
  });
});

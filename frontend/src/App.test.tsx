import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { App } from "./App";

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Answers every request with `body`, except a successful dataset list, which gets [] unless body is a list. */
function mockFetch(body: unknown, status = 200) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const datasetList = String(input) === "/api/datasets" && status === 200 && !Array.isArray(body);
    return new Response(JSON.stringify(datasetList ? [] : body), {
      status: datasetList ? 200 : status,
      headers: { "Content-Type": "application/json" },
    });
  });
}

describe("App shell", () => {
  it("renders navigation for every planned view", () => {
    mockFetch({ status: "ok", version: "0.1.0", database: "ready", schema_version: 1, detail: null });
    renderAt("/");
    const nav = screen.getByRole("navigation", { name: "Main" });
    for (const label of ["Overview", "Datasets", "Anomalies", "Root cause", "AI advisor"]) {
      expect(nav).toHaveTextContent(label);
    }
  });

  it("shows backend health from the API", async () => {
    mockFetch({ status: "degraded", version: "0.1.0", database: "missing", schema_version: null, detail: "run ingest" });
    renderAt("/");
    expect(await screen.findByText("missing")).toBeInTheDocument();
    expect(screen.getByText("run ingest")).toBeInTheDocument();
  });

  it("shows an error state when the API is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    renderAt("/");
    const alerts = await screen.findAllByRole("alert");
    expect(alerts.length).toBeGreaterThan(0);
    for (const a of alerts) expect(a).toHaveTextContent("Cannot reach the LogPulse API");
  });

  it("lists datasets returned by the API", async () => {
    mockFetch([
      {
        dataset_id: "openstack",
        name: "OpenStack (LogHub)",
        domain: "Cloud",
        description: "d",
        label_semantics: "4 instances",
        raw_available: true,
        ingested: false,
        event_count: null,
      },
    ]);
    renderAt("/datasets");
    expect(await screen.findByText("OpenStack (LogHub)")).toBeInTheDocument();
    expect(screen.getByText("raw files present")).toBeInTheDocument();
    expect(screen.getByText("not ingested")).toBeInTheDocument();
  });

  it("shows ingestion statistics for ingested datasets", async () => {
    const dataset = {
      dataset_id: "bgl",
      name: "BlueGene/L (LogHub)",
      domain: "HPC",
      description: "d",
      label_semantics: "alerts",
      raw_available: true,
      ingested: true,
      event_count: 7,
    };
    const stats = {
      dataset_id: "bgl", files: { "BGL.log": 7 }, lines_read: 7, events_parsed: 7, malformed: 1,
      continuation_lines: 0, missing_timestamp: 0, empty_lines: 0, encoding_errors: 0, unknown_level: 0,
      duplicates: 0, out_of_order: 0, first_ts: "2005-06-03T15:42:50.675872", last_ts: "2005-12-01T06:37:42",
      ground_truth_units: 2, duration_s: 0.02,
    };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const body = String(input).endsWith("/ingestion") ? stats : [dataset];
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    });
    renderAt("/datasets");
    const panel = await screen.findByTestId("ingestion-bgl");
    expect(panel).toHaveTextContent("Lines ingested");
    expect(panel).toHaveTextContent("2005-06-03 15:42:50");
    expect(panel).toHaveTextContent("BGL.log (7)");
  });

  it("shows API error details for failed requests", async () => {
    mockFetch({ detail: "boom" }, 500);
    renderAt("/datasets");
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
  });

  it("shows a not-found page for unknown routes", () => {
    mockFetch({});
    renderAt("/no-such-page");
    expect(screen.getByText("Page not found")).toBeInTheDocument();
  });
});

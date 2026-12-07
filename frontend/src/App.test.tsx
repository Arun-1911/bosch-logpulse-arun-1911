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

function mockFetch(body: unknown, status = 200) {
  return vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }),
  );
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
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach the LogPulse API");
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

  it("shows API error details for failed requests", async () => {
    mockFetch({ detail: "boom" }, 500);
    renderAt("/datasets");
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
  });

  it("marks unbuilt views as not implemented instead of showing data", () => {
    mockFetch({});
    renderAt("/anomalies");
    expect(screen.getByText(/Not implemented yet/)).toBeInTheDocument();
  });
});

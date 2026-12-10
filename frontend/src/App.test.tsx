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
    for (const label of ["Overview", "Explore", "Anomalies", "Root cause", "AI advisor"]) {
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

  it("shows API error details for failed requests", async () => {
    mockFetch({ detail: "boom" }, 500);
    renderAt("/anomalies");
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
  });

  it("shows a not-found page for unknown routes", () => {
    mockFetch({});
    renderAt("/no-such-page");
    expect(screen.getByText("Page not found")).toBeInTheDocument();
  });
});

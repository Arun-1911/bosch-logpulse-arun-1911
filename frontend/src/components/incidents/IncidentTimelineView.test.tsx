import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { IncidentTimelineView } from "./IncidentTimelineView";

const ev = (ts: string, known_at: string | null, kind: string, title: string) => ({
  ts, known_at, kind, title, detail: "", evidence: [],
});
const timeline = {
  incident_id: "INC-0050", dataset_id: "bgl", start_ts: "2005-11-16T17:00:00", end_ts: "2005-11-16T17:35:00",
  events: [
    ev("2005-11-16T17:00:00", "2005-11-16T17:05:00", "incident_start", "INC-0050 starts (critical)"),
    ev("2005-11-16T17:02:30", null, "first_sign", "Earliest sign for hypothesis #1"),
    ev("2005-11-16T17:05:00", "2005-11-16T17:05:00", "tier", "Risk tier Low (single impact)"),
    ev("2005-11-16T17:30:00", "2005-11-16T17:35:00", "alert", "rack suspicious errors on R56 (critical)"),
    ev("2005-11-16T17:35:00", "2005-11-16T17:35:00", "incident_end", "Last alert ends: 35.0 min after the start"),
  ],
  recovery: {
    incident_id: "INC-0050", decided_at: "2005-11-16T17:05:00", kind: "first_failure:memory_cpu",
    basis: "same kind", earlier: 11, median_min: 5, p25_min: 5, p75_min: 12.5, long_earlier: 1, actual_min: 35,
    evidence: [],
  },
  tier: null,
  notes: ["built from stored results", "Replay shows an event from its known_at time."],
};

function renderView() {
  vi.spyOn(globalThis, "fetch").mockImplementation(
    async () => new Response(JSON.stringify(timeline), { status: 200, headers: { "Content-Type": "application/json" } }),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <IncidentTimelineView datasetId="bgl" incidentId="INC-0050" />
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("IncidentTimelineView", () => {
  it("lists every event with the measured expected time to clear", async () => {
    renderView();
    expect(await screen.findByText("Risk tier Low (single impact)")).toBeInTheDocument();
    expect(screen.getByTestId("recovery")).toHaveTextContent(
      "earlier incidents (same kind, 11) lasted a median of 5 min (middle half 5–12.5 min",
    );
    expect(screen.getByText(/· retrospective/)).toBeInTheDocument();
    expect(screen.getByTestId("replay-clock")).toHaveTextContent("5 events");
  });

  it("replays only what was known at the chosen moment", async () => {
    renderView();
    const slider = await screen.findByLabelText("Replay time");
    fireEvent.change(slider, { target: { value: "0" } });
    expect(screen.getByTestId("replay-clock")).toHaveTextContent("known at 2005-11-16 17:05:00: 2 of 5 events");
    const row = (text: string) => screen.getByText(text).closest("li");
    expect(row("rack suspicious errors on R56 (critical)")).toHaveAttribute("data-known", "no");
    expect(row("Earliest sign for hypothesis #1")).toHaveAttribute("data-known", "no"); // retrospective
    expect(row("Risk tier Low (single impact)")).toHaveAttribute("data-known", "yes");
    fireEvent.click(screen.getByRole("button", { name: "Show all" }));
    expect(row("rack suspicious errors on R56 (critical)")).toHaveAttribute("data-known", "yes");
  });
});

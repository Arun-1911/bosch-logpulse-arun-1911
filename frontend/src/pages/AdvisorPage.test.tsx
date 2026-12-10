import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { citationHref } from "../components/advisor/AnswerCard";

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
const status = {
  claude_configured: false,
  groq_configured: false,
  model: "claude-opus-5-5",
  groq_model: "openai/gpt-oss-120b",
  default_mode: "offline",
  tools: [{ name: "get_incident", description: "d" }],
  notes: [],
};
const grounded = {
  dataset_id: "openstack",
  question: "Why did INC-0003 happen?",
  mode: "offline",
  model: null,
  answer:
    "INC-0003 Slow VM build (critical) [incident:INC-0003].\nRanked root-cause hypotheses:\n- The boot phase overran [hypothesis:INC-0003/H4]",
  refused: false,
  citations: [
    {
      id: "incident:INC-0003",
      kind: "incident",
      ref: "INC-0003",
      label: "Slow VM build",
      tool: "get_incident",
    },
    {
      id: "hypothesis:INC-0003/H4",
      kind: "hypothesis",
      ref: "INC-0003/H4",
      label: "boot phase",
      tool: "get_incident",
    },
  ],
  tool_calls: [
    {
      tool: "get_incident",
      input: { incident_id: "INC-0003" },
      ok: true,
      summary: "INC-0003",
    },
  ],
  grounding: {
    passed: true,
    cited: 2,
    invalid_citations: [],
    unsupported_numbers: [],
    uncited: false,
  },
  fallback_reason:
    "No Claude API credentials (set ANTHROPIC_API_KEY or run `ant auth login`); answered offline",
  generated_at: "2026-12-08T10:00:00Z",
  duration_s: 0.01,
  revisions: 0,
  trace: [],
};
const flagged = {
  ...grounded,
  question: "What failed?",
  mode: "claude",
  model: "claude-opus-5-5",
  answer: "42 builds failed [incident:INC-0003] [incident:INC-0999].",
  citations: [grounded.citations[0]],
  grounding: {
    passed: false,
    cited: 1,
    invalid_citations: ["incident:INC-0999"],
    unsupported_numbers: ["42"],
    uncited: false,
  },
  fallback_reason: null,
  revisions: 1,
  trace: ["claude", "tools", "claude", "check", "repair", "claude", "check"],
};

function mockApi(answer: unknown = grounded, st: unknown = status) {
  return vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input, init) => {
      const url = String(input);
      let body: unknown = { detail: "no route" };
      let code = 404;
      if (url === "/api/datasets") [code, body] = [200, [dataset]];
      else if (url.endsWith("/advisor/status")) [code, body] = [200, st];
      else if (url.endsWith("/advisor/ask") && init?.method === "POST")
        [code, body] = [200, answer];
      return new Response(JSON.stringify(body), {
        status: code,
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

describe("AdvisorPage", () => {
  it("sends the question for the selected dataset and renders citations as links", async () => {
    const spy = mockApi();
    renderAt("/advisor");
    expect(await screen.findByTestId("advisor-status")).toHaveTextContent(
      "No model API configured",
    );
    fireEvent.change(screen.getByLabelText("Question"), {
      target: { value: "Why did INC-0003 happen?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    const card = await screen.findByTestId("answer");
    const post = spy.mock.calls.find(([, init]) => init?.method === "POST");
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({
      dataset_id: "openstack",
      question: "Why did INC-0003 happen?",
      mode: "auto",
    });
    const chips = within(card).getAllByTestId("citation");
    expect(chips).toHaveLength(2);
    expect(chips[0].getAttribute("href")).toBe(
      "/root-cause?ds=openstack&incident=INC-0003",
    );
    expect(
      within(card).getByText(/grounded · 2 citations/),
    ).toBeInTheDocument();
    expect(within(card).getByText(/answered offline/)).toBeInTheDocument();
    expect(within(card).getAllByRole("listitem")[0]).toHaveTextContent(
      "The boot phase overran",
    );
  });

  it("flags citations no tool returned and unsupported numbers", async () => {
    mockApi(flagged);
    renderAt("/advisor");
    fireEvent.click(
      await screen.findByRole("button", {
        name: "What are the worst incidents?",
      }),
    );
    const card = await screen.findByTestId("answer");
    expect(within(card).getByText("⚠ not verified")).toBeInTheDocument();
    expect(within(card).getByTestId("invalid-citation")).toHaveTextContent(
      "incident:INC-0999",
    );
    expect(within(card).getByTestId("grounding-issues")).toHaveTextContent(
      "Numbers not found in any tool result: 42",
    );
    expect(
      within(card).getByText("Claude (claude-opus-5-5)"),
    ).toBeInTheDocument();
    expect(within(card).getByTestId("revisions")).toHaveTextContent(
      "rewritten once after failing the check",
    );
  });

  it("names Groq when it is the configured model and labels its answers", async () => {
    mockApi(
      { ...grounded, mode: "groq", model: "openai/gpt-oss-120b", fallback_reason: null },
      { ...status, groq_configured: true, default_mode: "groq" },
    );
    renderAt("/advisor");
    expect(await screen.findByTestId("advisor-status")).toHaveTextContent(
      "Groq advisor available (openai/gpt-oss-120b)",
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "Give me a summary" }),
    );
    const card = await screen.findByTestId("answer");
    expect(
      within(card).getByText("Groq (openai/gpt-oss-120b)"),
    ).toBeInTheDocument();
  });

  it("says nothing about rewriting when the first answer passed", async () => {
    mockApi(grounded);
    renderAt("/advisor");
    fireEvent.click(
      await screen.findByRole("button", {
        name: "What are the worst incidents?",
      }),
    );
    const card = await screen.findByTestId("answer");
    expect(within(card).queryByTestId("revisions")).toBeNull();
  });
});

describe("citationHref", () => {
  it("points each kind at the view that shows it", () => {
    expect(citationHref({ kind: "anomaly", ref: "x" }, "bgl")).toBe(
      "/anomalies?ds=bgl",
    );
    expect(
      citationHref({ kind: "artifact", ref: "prediction_run" }, "bgl"),
    ).toBe("/risk?ds=bgl");
    expect(
      citationHref({ kind: "artifact", ref: "rca_evaluation" }, "bgl"),
    ).toBe("/root-cause?ds=bgl");
    expect(citationHref({ kind: "template", ref: "T12" }, "bgl")).toBe(
      "/explore?ds=bgl",
    );
    expect(
      citationHref({ kind: "recommendation", ref: "INC-0012/R1" }, "bgl"),
    ).toBe("/root-cause?ds=bgl&incident=INC-0012");
  });
});

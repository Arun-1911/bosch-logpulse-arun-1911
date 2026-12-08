import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { AgentGraphView } from "../api/types";
import { AgentsView } from "./AgentsPage";

const node = (
  id: string,
  role: string,
  reads_labels = false,
  command: string | null = null,
) => ({
  id,
  role,
  reads_labels,
  command,
});
const step = (
  agent: string,
  status: "ok" | "failed",
  summary: string,
  reads_labels = false,
) => ({
  agent,
  role: "",
  status,
  reads_labels,
  command: "",
  started_at: "2026-12-08T10:00:00",
  duration_s: 1.25,
  summary,
});
const view: AgentGraphView = {
  dataset_id: "bgl",
  nodes: [
    node("__start__", "start"),
    node("inspector", "checks that the dataset was ingested"),
    node(
      "supervisor",
      "routes to the next agent, to the evaluator, or to the end",
    ),
    node("template_miner", "mines log templates", false, "logpulse analyse"),
    node("evaluator", "scores the stored results", true, "logpulse evaluate-*"),
    node("__end__", "end"),
  ],
  edges: [],
  mermaid: "graph TD;",
  last_run: {
    dataset_id: "bgl",
    started_at: "2026-12-08T10:00:00",
    finished_at: "2026-12-08T10:05:00",
    status: "failed",
    evaluate: true,
    start_from: "template_miner",
    steps: [
      step("inspector", "ok", "100 events stored"),
      step("template_miner", "failed", "RuntimeError: boom"),
    ],
    path: ["inspector", "supervisor", "template_miner", "supervisor"],
    notes: [],
  },
  notes: ["Only the evaluator reads labels."],
};

describe("AgentsView", () => {
  it("lists the agents in order with their last result, and marks the label reader", () => {
    render(<AgentsView view={view} />);
    const items = within(screen.getByTestId("agent-list")).getAllByRole(
      "listitem",
    );
    expect(items.map((li) => li.dataset.agent)).toEqual([
      "inspector",
      "template_miner",
      "evaluator",
    ]);
    expect(items[1]).toHaveTextContent("failed · 1.3 s");
    expect(items[1]).toHaveTextContent("RuntimeError: boom");
    expect(items[2]).toHaveTextContent("reads labels · runs last");
    expect(items[2]).not.toHaveTextContent("ok ·");
    expect(screen.getByTestId("agent-run")).toHaveTextContent(
      "Path: inspector → supervisor → template_miner → supervisor",
    );
  });

  it("says how to start a run when there is none", () => {
    render(<AgentsView view={{ ...view, last_run: null }} />);
    expect(
      screen.getByText("Run: logpulse agents run bgl --evaluate"),
    ).toBeInTheDocument();
  });
});

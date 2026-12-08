import { useQuery } from "@tanstack/react-query";
import { Notes } from "../components/Notes";
import { api, ApiError } from "../api/client";
import type { AgentGraphView, AgentStep } from "../api/types";
import { DatasetTabs, useIngestedDataset } from "../components/DatasetTabs";
import { Panel } from "../components/Panel";
import { EmptyState, ErrorState, Loading } from "../components/StateViews";
import { fmtTs } from "../lib/format";

export function AgentsPage() {
  const { datasets, ingested, current, select } = useIngestedDataset();
  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="page-title">Agents</h1>
          <p className="page-lede">The pipeline as a LangGraph graph.</p>
        </div>
        <DatasetTabs ingested={ingested} current={current} onSelect={select} />
      </header>
      {datasets.isPending && <Loading label="Loading datasets…" />}
      {datasets.isError && (
        <ErrorState error={datasets.error} onRetry={() => datasets.refetch()} />
      )}
      {datasets.data && ingested.length === 0 && (
        <EmptyState title="No dataset ingested yet" />
      )}
      {current && <DatasetAgents key={current} datasetId={current} />}
    </section>
  );
}

function DatasetAgents({ datasetId }: { datasetId: string }) {
  const q = useQuery({
    queryKey: ["agents", datasetId],
    queryFn: ({ signal }) => api.agents(datasetId, signal),
    retry: false,
  });
  if (q.isPending) return <Loading label="Loading agents…" />;
  if (q.isError) {
    if (q.error instanceof ApiError && q.error.status === 404)
      return <EmptyState title="Unknown dataset">{q.error.message}</EmptyState>;
    return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  }
  return <AgentsView view={q.data} />;
}

const STATUS_TONE: Record<AgentStep["status"], string> = {
  ok: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  failed: "bg-red-50 text-red-800 ring-red-200",
  skipped: "bg-neutral-100 text-neutral-600 ring-neutral-200",
};

export function AgentsView({ view }: { view: AgentGraphView }) {
  const run = view.last_run;
  const steps = new Map(run?.steps.map((s) => [s.agent, s]) ?? []);
  const agents = view.nodes.filter(
    (n) => !n.id.startsWith("__") && n.id !== "supervisor",
  );
  const supervisor = view.nodes.find((n) => n.id === "supervisor");
  return (
    <div className="space-y-6">
      <Panel
        title="Agent graph"
        subtitle={
          supervisor
            ? `After every agent the supervisor ${supervisor.role}. A failed agent ends the run, so no later stage runs on stale input.`
            : undefined
        }
      >
        <ol className="relative" data-testid="agent-list">
          {agents.map((n, i) => {
            const s = steps.get(n.id);
            return (
              <li
                key={n.id}
                className="relative grid grid-cols-[2rem_1fr] gap-x-4 pb-5 last:pb-0"
                data-agent={n.id}
              >
                {i < agents.length - 1 && (
                  <span aria-hidden className="absolute top-8 bottom-0 left-4 w-px -translate-x-1/2 bg-line" />
                )}
                <span
                  aria-hidden
                  className={`relative z-10 grid size-8 place-items-center rounded-full border font-mono text-[11px] ${
                    s?.status === "ok"
                      ? "border-ink bg-ink text-white"
                      : s?.status === "failed"
                        ? "border-brand-600 bg-brand-600 text-white"
                        : "border-line bg-white text-neutral-400"
                  }`}
                >
                  {String(i + 1).padStart(2, "0")}
                </span>
                <div className="min-w-0 pt-1">
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="font-mono font-medium text-ink">{n.id}</span>
                  {n.reads_labels && (
                    <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-amber-200">
                      reads labels · runs last
                    </span>
                  )}
                  {s && (
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ${STATUS_TONE[s.status]}`}
                    >
                      {s.status} · {s.duration_s.toFixed(1)} s
                    </span>
                  )}
                  {n.command && (
                    <code className="ml-auto text-[11px] text-neutral-400">{n.command}</code>
                  )}
                </div>
                <p className="mt-0.5 text-xs text-neutral-500">{n.role}</p>
                {s && (
                  <p className="mt-1 text-xs text-neutral-800">{s.summary}</p>
                )}
                </div>
              </li>
            );
          })}
        </ol>
      </Panel>
      <Panel title="Last run">
        {run ? (
          <div
            className="space-y-2 text-xs text-neutral-700"
            data-testid="agent-run"
          >
            <p>
              <span
                className={`rounded px-1.5 py-0.5 font-medium ring-1 ${STATUS_TONE[run.status]}`}
              >
                {run.status}
              </span>{" "}
              started {fmtTs(run.started_at)}, from {run.start_from},{" "}
              {run.evaluate ? "with" : "without"} the evaluator.
            </p>
            <p className="break-words text-neutral-500">
              Path: {run.path.join(" → ")}
            </p>
          </div>
        ) : (
          <EmptyState title="No agent run yet">
            Run: logpulse agents run {view.dataset_id} --evaluate
          </EmptyState>
        )}
      </Panel>
      <Notes>
        {view.notes.map((n) => (
          <li key={n}>• {n}</li>
        ))}
      </Notes>
    </div>
  );
}

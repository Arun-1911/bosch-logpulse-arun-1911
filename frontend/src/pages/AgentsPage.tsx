import { useQuery } from "@tanstack/react-query";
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
          <h1 className="text-2xl font-semibold text-slate-900">Agents</h1>
          <p className="text-sm text-slate-500">
            The pipeline as a LangGraph graph: a supervisor routes one dataset
            through each analysis agent in turn, then to the evaluator, the only
            agent that reads labels.
          </p>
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
  skipped: "bg-slate-100 text-slate-600 ring-slate-200",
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
        <ol className="space-y-2" data-testid="agent-list">
          {agents.map((n, i) => {
            const s = steps.get(n.id);
            return (
              <li
                key={n.id}
                className="rounded-md border border-slate-200 p-3"
                data-agent={n.id}
              >
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="tabular-nums text-slate-400">{i + 1}.</span>
                  <span className="font-medium text-slate-900">{n.id}</span>
                  {n.reads_labels && (
                    <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-amber-200">
                      reads labels · runs last
                    </span>
                  )}
                  {s && (
                    <span
                      className={`rounded px-1.5 py-0.5 text-[11px] font-medium ring-1 ${STATUS_TONE[s.status]}`}
                    >
                      {s.status} · {s.duration_s.toFixed(1)} s
                    </span>
                  )}
                  {n.command && (
                    <code className="text-xs text-slate-500">{n.command}</code>
                  )}
                </div>
                <p className="mt-1 text-xs text-slate-600">{n.role}</p>
                {s && (
                  <p className="mt-1 text-xs text-slate-800">{s.summary}</p>
                )}
              </li>
            );
          })}
        </ol>
      </Panel>
      <Panel title="Last run">
        {run ? (
          <div
            className="space-y-2 text-xs text-slate-700"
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
            <p className="break-words text-slate-500">
              Path: {run.path.join(" → ")}
            </p>
          </div>
        ) : (
          <EmptyState title="No agent run yet">
            Run: logpulse agents run {view.dataset_id} --evaluate
          </EmptyState>
        )}
      </Panel>
      <ul className="list-disc space-y-1 pl-5 text-xs text-slate-500">
        {view.notes.map((n) => (
          <li key={n}>{n}</li>
        ))}
      </ul>
    </div>
  );
}

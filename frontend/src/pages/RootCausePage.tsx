import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router";
import { api, ApiError } from "../api/client";
import type { HypothesisKind, RcaRun, RootCauseQuery } from "../api/types";
import { DatasetTabs, useIngestedDataset } from "../components/DatasetTabs";
import { SeverityBadge } from "../components/detection/AnomalyTable";
import { Panel } from "../components/Panel";
import {
  HypothesisItem,
  KIND_LABEL,
  RecommendationItem,
} from "../components/rca/RcaParts";
import { EmptyState, ErrorState, Loading } from "../components/StateViews";
import { fmtInt, fmtRate, fmtTs } from "../lib/format";

const PAGE = 20;

export function RootCausePage() {
  const { datasets, ingested, current, select } = useIngestedDataset();
  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Root cause</h1>
          <p className="text-sm text-slate-500">
            For each incident, explanations tested against data from before it,
            ranked by how unusual they are. They show where to look first; they
            do not prove a cause.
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
      {current && <DatasetRootCauses key={current} datasetId={current} />}
    </section>
  );
}

function DatasetRootCauses({ datasetId }: { datasetId: string }) {
  const run = useQuery({
    queryKey: ["rca-run", datasetId],
    queryFn: ({ signal }) => api.rcaRun(datasetId, signal),
    retry: false,
  });
  if (run.isPending) return <Loading label="Loading root-cause analysis…" />;
  if (run.isError) {
    if (run.error instanceof ApiError && run.error.status === 404)
      return (
        <EmptyState title="Root causes have not been analysed yet">
          {run.error.message}
        </EmptyState>
      );
    return <ErrorState error={run.error} onRetry={() => run.refetch()} />;
  }
  return (
    <div className="space-y-6" data-testid={`rca-${datasetId}`}>
      <RunFacts r={run.data} />
      <Panel
        title="Incidents"
        subtitle="Select an incident for its ranked hypotheses, the alternatives that were ruled out, and what to do."
      >
        <Browser datasetId={datasetId} />
      </Panel>
      <Panel
        title="Evaluation against the labels"
        subtitle="Computed by logpulse evaluate-rca. The analysis never sees the labels."
      >
        <RcaEvaluationView datasetId={datasetId} />
      </Panel>
    </div>
  );
}

function RunFacts({ r }: { r: RcaRun }) {
  const kinds = Object.entries(r.top_kinds)
    .map(([k, n]) => `${KIND_LABEL[k as HypothesisKind] ?? k} ${n}`)
    .join(" · ");
  const facts: [string, string, string][] = [
    [
      "Incidents analysed",
      fmtInt(r.incidents),
      `${fmtInt(r.explained)} with strong or moderate support`,
    ],
    ["First-ranked hypothesis", kinds || "none", "kind, per incident"],
    [
      "Recommendations",
      fmtInt(r.recommendations),
      `from ${Object.keys(r.playbook_hits).length} playbook rules`,
    ],
    [
      "Config",
      r.config_hash,
      `playbook ${r.playbook_hash} · ${r.duration_s.toFixed(1)} s`,
    ],
  ];
  return (
    <div className="space-y-3">
      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {facts.map(([label, value, hint]) => (
          <div
            key={label}
            className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm"
          >
            <dt className="text-xs text-slate-500">{label}</dt>
            <dd className="mt-0.5 text-sm font-semibold tabular-nums text-slate-900">
              {value}
            </dd>
            <dd className="text-[11px] text-slate-400">{hint}</dd>
          </div>
        ))}
      </dl>
      <p className="text-xs text-slate-600">{r.method}</p>
      <ul className="space-y-0.5 text-xs text-slate-500">
        {r.notes.map((n) => (
          <li key={n}>• {n}</li>
        ))}
      </ul>
    </div>
  );
}

function Browser({ datasetId }: { datasetId: string }) {
  const [params, setParams] = useSearchParams();
  const [explainedOnly, setExplainedOnly] = useState(false);
  const [kind, setKind] = useState<HypothesisKind | "">("");
  const [offset, setOffset] = useState(0);
  const query: RootCauseQuery = {
    explained: explainedOnly ? true : undefined,
    kind: kind || undefined,
    limit: PAGE,
    offset,
  };
  const q = useQuery({
    queryKey: ["root-causes", datasetId, query],
    queryFn: ({ signal }) => api.rootCauses(datasetId, query, signal),
    placeholderData: (prev) => prev,
  });
  const selected = params.get("incident");
  const choose = (id: string | null) => {
    const next = new URLSearchParams(params);
    if (id) next.set("incident", id);
    else next.delete("incident");
    setParams(next, { replace: true });
  };
  const current = selected ?? q.data?.items[0]?.incident_id ?? null;
  const cls = "rounded-md border border-slate-300 bg-white px-2 py-1 text-sm";
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-1.5">
          <span className="text-slate-500">First-ranked</span>
          <select
            aria-label="First-ranked kind"
            className={cls}
            value={kind}
            onChange={(e) => (
              setKind(e.target.value as HypothesisKind | ""),
              setOffset(0),
              choose(null)
            )}
          >
            <option value="">Any</option>
            {Object.entries(KIND_LABEL).map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1.5 text-slate-600">
          <input
            type="checkbox"
            checked={explainedOnly}
            onChange={(e) => (
              setExplainedOnly(e.target.checked),
              setOffset(0),
              choose(null)
            )}
          />
          Only incidents with strong or moderate support
        </label>
      </div>
      {q.isPending && <Loading label="Loading analyses…" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data && q.data.total === 0 && (
        <p className="p-4 text-sm text-slate-500">
          No incidents match these filters.
        </p>
      )}
      {q.data && q.data.total > 0 && (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <div>
            <ul
              className="divide-y divide-slate-100 rounded border border-slate-200"
              data-testid="rca-list"
            >
              {q.data.items.map((a) => (
                <li key={a.incident_id}>
                  <button
                    type="button"
                    onClick={() => choose(a.incident_id)}
                    aria-current={a.incident_id === current}
                    className={`w-full px-3 py-2 text-left text-xs hover:bg-slate-50 ${a.incident_id === current ? "bg-sky-50" : ""}`}
                  >
                    <span className="flex items-center gap-2">
                      <SeverityBadge severity={a.severity} />
                      <span className="font-medium text-slate-800">
                        {a.title}
                      </span>
                    </span>
                    <span className="mt-0.5 block text-slate-500">
                      {a.incident_id} · {fmtTs(a.start_ts)} ·{" "}
                      {a.hypotheses[0]
                        ? KIND_LABEL[a.hypotheses[0].kind]
                        : "unexplained"}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            <div className="mt-2 flex items-center justify-between text-xs text-slate-500">
              <span>
                {offset + 1}–{Math.min(offset + PAGE, q.data.total)} of{" "}
                {fmtInt(q.data.total)}
              </span>
              <span className="space-x-2">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => (setOffset(offset - PAGE), choose(null))}
                  className="text-sky-700 disabled:text-slate-300"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={offset + PAGE >= q.data.total}
                  onClick={() => (setOffset(offset + PAGE), choose(null))}
                  className="text-sky-700 disabled:text-slate-300"
                >
                  Next
                </button>
              </span>
            </div>
          </div>
          {current && (
            <Detail key={current} datasetId={datasetId} incidentId={current} />
          )}
        </div>
      )}
    </div>
  );
}

function Detail({
  datasetId,
  incidentId,
}: {
  datasetId: string;
  incidentId: string;
}) {
  const q = useQuery({
    queryKey: ["root-cause", datasetId, incidentId],
    queryFn: ({ signal }) => api.rootCause(datasetId, incidentId, signal),
  });
  if (q.isPending) return <Loading label="Loading analysis…" />;
  if (q.isError)
    return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const { analysis: a, recommendations } = q.data;
  const rankOf = (id: string | null) =>
    a.hypotheses.find((h) => h.hypothesis_id === id)?.rank ?? null;
  return (
    <div className="space-y-4" data-testid="rca-detail">
      <div>
        <p className="flex flex-wrap items-center gap-2 text-sm">
          <SeverityBadge severity={a.severity} />
          <span className="font-semibold text-slate-900">{a.title}</span>
        </p>
        <p className="mt-0.5 text-xs text-slate-500">
          {a.incident_id} · {fmtTs(a.start_ts)} to {fmtTs(a.end_ts)} ·{" "}
          {a.templates_tested} templates tested against{" "}
          {fmtInt(a.baseline_bins)} earlier bins
        </p>
        <p className="mt-2 text-sm text-slate-800">{a.summary}</p>
      </div>
      <section>
        <h3 className="mb-1 text-xs font-semibold text-slate-700">
          Ranked hypotheses
        </h3>
        {a.hypotheses.length === 0 ? (
          <p className="text-xs text-slate-500">
            None is supported by the logs.
          </p>
        ) : (
          <ol className="space-y-2">
            {a.hypotheses.map((h) => (
              <HypothesisItem key={h.hypothesis_id} h={h} />
            ))}
          </ol>
        )}
      </section>
      {a.considered.length > 0 && (
        <details data-testid="considered">
          <summary className="cursor-pointer text-xs font-semibold text-slate-700">
            Checked and ruled out ({a.considered.length})
          </summary>
          <ul className="mt-2 space-y-2">
            {a.considered.map((h) => (
              <HypothesisItem key={h.hypothesis_id} h={h} />
            ))}
          </ul>
        </details>
      )}
      <section>
        <h3 className="mb-1 text-xs font-semibold text-slate-700">
          Recommendations
        </h3>
        {recommendations.length === 0 ? (
          <p className="text-xs text-slate-500">
            No recommendation: no hypothesis is supported.
          </p>
        ) : (
          <ul className="space-y-2">
            {recommendations.map((r) => (
              <RecommendationItem
                key={r.recommendation_id}
                r={r}
                rankOf={rankOf}
              />
            ))}
          </ul>
        )}
      </section>
      <ul className="space-y-0.5 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
        {a.caveats.map((c) => (
          <li key={c}>• {c}</li>
        ))}
      </ul>
    </div>
  );
}

function RcaEvaluationView({ datasetId }: { datasetId: string }) {
  const q = useQuery({
    queryKey: ["rca-evaluation", datasetId],
    queryFn: ({ signal }) => api.rcaEvaluation(datasetId, signal),
    retry: false,
  });
  if (q.isPending) return <Loading label="Loading evaluation…" />;
  if (q.isError) {
    if (q.error instanceof ApiError && q.error.status === 404)
      return (
        <EmptyState title="Not evaluated yet">{q.error.message}</EmptyState>
      );
    return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  }
  const ev = q.data;
  const checks = Object.entries(ev.checks);
  return (
    <div className="space-y-3" data-testid="rca-evaluation">
      {ev.scores.length > 0 && (
        <table className="w-full text-left text-xs">
          <caption className="mb-1 text-left text-slate-500">
            Incidents where the pick points at the dominant labelled failure
            category (95% Clopper–Pearson).
          </caption>
          <thead className="text-slate-500">
            <tr>
              <th className="py-1 pr-2 font-medium">Method</th>
              <th className="py-1 text-right font-medium">Hits</th>
            </tr>
          </thead>
          <tbody>
            {ev.scores.map((s) => {
              const baseline = s.method.startsWith("baseline");
              return (
                <tr
                  key={s.method}
                  className={`border-t border-slate-100 tabular-nums ${baseline ? "text-slate-500" : ""}`}
                >
                  <td className="py-1 pr-2">
                    {baseline && (
                      <span className="mr-1 rounded bg-slate-100 px-1 text-[10px] text-slate-600">
                        baseline
                      </span>
                    )}
                    {baseline ? s.method.replace(/^baseline: /, "") : s.method}
                  </td>
                  <td className="py-1 text-right whitespace-nowrap">
                    {fmtRate(s.hits)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {checks.length > 0 && (
        <table className="w-full text-left text-xs" data-testid="rca-checks">
          <thead className="text-slate-500">
            <tr>
              <th className="py-1 pr-2 font-medium">Labelled instance</th>
              <th className="py-1 font-medium">First-ranked hypothesis</th>
            </tr>
          </thead>
          <tbody>
            {checks.map(([unit, text]) => (
              <tr key={unit} className="border-t border-slate-100 align-top">
                <td className="py-1 pr-2">
                  <code className="text-[11px]">{unit.slice(0, 8)}</code>
                </td>
                <td className="py-1">{text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <ul className="space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
        {ev.notes.map((n) => (
          <li key={n}>• {n}</li>
        ))}
      </ul>
      <p className="text-[11px] text-slate-400">
        Root-cause config {ev.rca_config_hash} · evaluated{" "}
        {fmtTs(ev.generated_at)}
      </p>
    </div>
  );
}

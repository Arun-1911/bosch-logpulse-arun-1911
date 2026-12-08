import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError } from "../api/client";
import type { CorrelationRun, IncidentQuery, Severity } from "../api/types";
import { DatasetTabs, useIngestedDataset } from "../components/DatasetTabs";
import { SeverityBadge } from "../components/detection/AnomalyTable";
import { CorrelationEvaluationView } from "../components/incidents/CorrelationEvaluationView";
import { fmtBasis } from "../components/incidents/EvidenceGraphView";
import { IncidentDetailPanel } from "../components/incidents/IncidentDetailPanel";
import { Panel } from "../components/Panel";
import { EmptyState, ErrorState, Loading } from "../components/StateViews";
import { fmtInt, fmtTs } from "../lib/format";

const PAGE = 20;
const BASES = [
  "same_session",
  "same_request",
  "shared_template",
  "shared_location",
  "same_service",
  "temporal_proximity",
  "time_chain",
  "same_rack",
];

export function IncidentsPage() {
  const { datasets, ingested, current, select } = useIngestedDataset();
  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">
            Incidents &amp; correlation
          </h1>
          <p className="text-sm text-slate-500">
            Anomalies grouped by shared VM, request, template or location (BGL
            rack alerts: by time on the machine). Every link says why it exists;
            links are correlation, not causation.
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
      {current && <DatasetIncidents key={current} datasetId={current} />}
    </section>
  );
}

function DatasetIncidents({ datasetId }: { datasetId: string }) {
  const run = useQuery({
    queryKey: ["correlation-run", datasetId],
    queryFn: ({ signal }) => api.correlationRun(datasetId, signal),
    retry: false,
  });
  if (run.isPending) return <Loading label="Loading correlation run…" />;
  if (run.isError) {
    if (run.error instanceof ApiError && run.error.status === 404)
      return (
        <EmptyState title="Incidents have not been built yet">
          {run.error.message}
        </EmptyState>
      );
    return <ErrorState error={run.error} onRetry={() => run.refetch()} />;
  }
  return (
    <div className="space-y-6" data-testid={`incidents-${datasetId}`}>
      <RunFacts r={run.data} />
      <Panel
        title="Incidents"
        subtitle="Select an incident for its member anomalies, the links between them and its evidence graph."
      >
        <IncidentBrowser datasetId={datasetId} />
      </Panel>
      <Panel
        title="Evaluation against the labels"
        subtitle="Computed by logpulse evaluate-correlation; grouping never sees the labels."
      >
        <CorrelationEvaluationView datasetId={datasetId} />
      </Panel>
    </div>
  );
}

function RunFacts({ r }: { r: CorrelationRun }) {
  const hubs = Object.entries(r.hub_keys_excluded);
  return (
    <div className="space-y-3">
      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {(
          [
            [
              "Anomalies grouped",
              fmtInt(r.anomalies_grouped),
              [
                `${fmtInt(r.baseline_anomalies_excluded)} baseline findings`,
                r.comparison_anomalies_excluded
                  ? `${fmtInt(r.comparison_anomalies_excluded)} comparison-detector anomalies`
                  : "",
              ]
                .filter(Boolean)
                .join(" and ") + " not grouped",
            ],
            [
              "Incidents",
              fmtInt(r.incidents),
              `${fmtInt(r.multi_anomaly_incidents)} with several anomalies`,
            ],
            [
              "Links",
              Object.entries(r.basis_counts)
                .map(([b, n]) => `${b.replaceAll("_", " ")} ${n}`)
                .join(" · ") || "none",
              "a link can have several bases",
            ],
            [
              "Config",
              r.config_hash,
              `detection ${r.detection_config_hash} · ${r.duration_s.toFixed(1)} s`,
            ],
          ] as [string, string, string][]
        ).map(([label, value, hint]) => (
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
      {hubs.length > 0 && (
        <p className="text-xs text-slate-500">
          Not used as correlation keys (shared by too many VM sessions to
          identify a request):{" "}
          {hubs.map(([k, n]) => `${k} (${fmtInt(n)} sessions)`).join(", ")}
        </p>
      )}
    </div>
  );
}

function IncidentBrowser({ datasetId }: { datasetId: string }) {
  const [severity, setSeverity] = useState<Severity | "">("");
  const [basis, setBasis] = useState("");
  const [multi, setMulti] = useState(false);
  const [sort, setSort] = useState<"time" | "severity" | "size">("time");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const params: IncidentQuery = {
    severity: severity || undefined,
    basis: basis || undefined,
    min_anomalies: multi ? 2 : undefined,
    sort,
    limit: PAGE,
    offset,
  };
  const q = useQuery({
    queryKey: ["incidents", datasetId, params],
    queryFn: ({ signal }) => api.incidents(datasetId, params, signal),
    placeholderData: (prev) => prev,
  });
  const reset = () => {
    setOffset(0);
    setSelected(null);
  };
  const cls = "rounded-md border border-slate-300 bg-white px-2 py-1 text-sm";
  const current = selected ?? q.data?.items[0]?.incident_id ?? null;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-1.5">
          <span className="text-slate-500">Severity</span>
          <select
            aria-label="Severity"
            className={cls}
            value={severity}
            onChange={(e) => (
              setSeverity(e.target.value as Severity | ""),
              reset()
            )}
          >
            <option value="">All</option>
            {["critical", "high", "medium", "low"].map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1.5">
          <span className="text-slate-500">Correlated by</span>
          <select
            aria-label="Correlated by"
            className={cls}
            value={basis}
            onChange={(e) => (setBasis(e.target.value), reset())}
          >
            <option value="">Any</option>
            {BASES.map((b) => (
              <option key={b} value={b}>
                {b.replaceAll("_", " ")}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1.5">
          <span className="text-slate-500">Sort</span>
          <select
            aria-label="Sort"
            className={cls}
            value={sort}
            onChange={(e) => (setSort(e.target.value as typeof sort), reset())}
          >
            <option value="time">Time</option>
            <option value="severity">Severity</option>
            <option value="size">Size</option>
          </select>
        </label>
        <label className="flex items-center gap-1.5 text-slate-600">
          <input
            type="checkbox"
            checked={multi}
            onChange={(e) => (setMulti(e.target.checked), reset())}
          />
          Only incidents with several anomalies
        </label>
      </div>
      {q.isPending && <Loading label="Loading incidents…" />}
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
              data-testid="incident-list"
            >
              {q.data.items.map((i) => (
                <li key={i.incident_id}>
                  <button
                    type="button"
                    onClick={() => setSelected(i.incident_id)}
                    aria-current={i.incident_id === current}
                    className={`w-full px-3 py-2 text-left text-xs hover:bg-slate-50 ${i.incident_id === current ? "bg-sky-50" : ""}`}
                  >
                    <span className="flex items-center gap-2">
                      <SeverityBadge severity={i.severity} />
                      <span className="font-medium text-slate-800">
                        {i.title}
                      </span>
                    </span>
                    <span className="mt-0.5 block text-slate-500">
                      {i.incident_id} · {fmtTs(i.detected_at ?? i.start_ts)} ·{" "}
                      {i.anomaly_ids.length} anomal
                      {i.anomaly_ids.length === 1 ? "y" : "ies"}
                      {i.correlation_basis.length > 0 &&
                        ` · ${fmtBasis(i.correlation_basis)}`}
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
                  onClick={() => (setOffset(offset - PAGE), setSelected(null))}
                  className="text-sky-700 disabled:text-slate-300"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={offset + PAGE >= q.data.total}
                  onClick={() => (setOffset(offset + PAGE), setSelected(null))}
                  className="text-sky-700 disabled:text-slate-300"
                >
                  Next
                </button>
              </span>
            </div>
          </div>
          {current && (
            <IncidentDetailPanel
              key={current}
              datasetId={datasetId}
              incidentId={current}
            />
          )}
        </div>
      )}
    </div>
  );
}

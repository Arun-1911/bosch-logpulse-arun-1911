import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError } from "../api/client";
import type { DetectionRun } from "../api/types";
import { DatasetTabs, useIngestedDataset } from "../components/DatasetTabs";
import { AnomalyTable } from "../components/detection/AnomalyTable";
import { DetectionEvaluationView } from "../components/detection/DetectionEvaluationView";
import { Panel } from "../components/Panel";
import { EmptyState, ErrorState, Loading } from "../components/StateViews";
import { fmtDetector, fmtInt, fmtTs } from "../lib/format";

export function AnomaliesPage() {
  const { datasets, ingested, current, select } = useIngestedDataset();
  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Anomalies</h1>
          <p className="text-sm text-slate-500">
            Label-free detectors replayed in time order: each one only uses data
            from before the moment it fires. Labels are used in the evaluation
            section only.
          </p>
        </div>
        <DatasetTabs ingested={ingested} current={current} onSelect={select} />
      </header>
      {datasets.isPending && <Loading label="Loading datasets…" />}
      {datasets.isError && (
        <ErrorState error={datasets.error} onRetry={() => datasets.refetch()} />
      )}
      {datasets.data && ingested.length === 0 && (
        <EmptyState title="No dataset ingested yet">
          Run <code>logpulse ingest all</code>,{" "}
          <code>logpulse analyse all</code>, then{" "}
          <code>logpulse detect all</code>.
        </EmptyState>
      )}
      {current && <DatasetAnomalies key={current} datasetId={current} />}
    </section>
  );
}

function DatasetAnomalies({ datasetId }: { datasetId: string }) {
  const [detector, setDetector] = useState("");
  const run = useQuery({
    queryKey: ["detection-run", datasetId],
    queryFn: ({ signal }) => api.detectionRun(datasetId, signal),
    retry: false,
  });
  if (run.isPending) return <Loading label="Loading detection run…" />;
  if (run.isError) {
    if (run.error instanceof ApiError && run.error.status === 404)
      return (
        <EmptyState title="Detection has not run yet">
          {run.error.message}
        </EmptyState>
      );
    return <ErrorState error={run.error} onRetry={() => run.refetch()} />;
  }
  const r = run.data;
  return (
    <div className="space-y-6" data-testid={`anomalies-${datasetId}`}>
      <RunFacts r={r} />
      <div
        className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3"
        data-testid="detector-cards"
      >
        {r.detectors.map((d) => (
          <button
            key={d.detector}
            type="button"
            onClick={() =>
              setDetector(d.detector === detector ? "" : d.detector)
            }
            aria-pressed={d.detector === detector}
            className={`rounded-lg border bg-white p-3 text-left shadow-sm hover:border-sky-300 ${d.detector === detector ? "border-sky-400 ring-1 ring-sky-300" : "border-slate-200"}`}
          >
            <div className="flex items-baseline justify-between gap-2">
              <span className="font-medium text-slate-900">
                {fmtDetector(d.detector)}
              </span>
              <span className="text-lg font-semibold tabular-nums text-slate-900">
                {fmtInt(d.anomalies)}
              </span>
            </div>
            <p className="text-[11px] text-slate-400">
              per {d.unit_type}
              {d.is_baseline && (
                <span className="ml-1 rounded bg-slate-100 px-1 text-slate-600">
                  baseline for comparison
                </span>
              )}
            </p>
            <p className="mt-1 text-xs text-slate-600">{d.description}</p>
          </button>
        ))}
      </div>
      <Panel
        title="Detected anomalies"
        subtitle="Select a row for its metrics and the log lines behind it. Scores are detector scores, not probabilities."
      >
        <AnomalyTable
          datasetId={datasetId}
          detectors={r.detectors}
          detector={detector}
          onDetector={setDetector}
        />
      </Panel>
      <Panel
        title="Evaluation against the labels"
        subtitle="Computed by logpulse evaluate-detection; the detectors never see these labels."
      >
        <DetectionEvaluationView
          datasetId={datasetId}
          detectors={r.detectors}
        />
      </Panel>
    </div>
  );
}

function RunFacts({ r }: { r: DetectionRun }) {
  const facts: [string, string, string?][] = [
    ...Object.entries(r.units_scored).map(
      ([u, n]): [string, string, string] => [
        `${u}s scored`,
        fmtInt(n),
        "after warm-up",
      ],
    ),
    ["Warm-up", r.warmup_end ? fmtTs(r.warmup_end) : "—", r.warmup],
    ["Config", r.config_hash, `templates ${r.template_config_hash}`],
    ["Run", fmtTs(r.generated_at), `${r.duration_s.toFixed(1)} s`],
  ];
  return (
    <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {facts.map(([label, value, hint]) => (
        <div
          key={label}
          className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm"
        >
          <dt className="text-xs text-slate-500">{label}</dt>
          <dd className="mt-0.5 font-semibold tabular-nums text-slate-900">
            {value}
          </dd>
          {hint && <dd className="text-[11px] text-slate-400">{hint}</dd>}
        </div>
      ))}
    </dl>
  );
}

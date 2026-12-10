import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError } from "../api/client";
import type { DetectionRun } from "../api/types";
import { DatasetTabs, useIngestedDataset } from "../components/DatasetTabs";
import { AnomalyTable } from "../components/detection/AnomalyTable";
import { DetectionEvaluationView } from "../components/detection/DetectionEvaluationView";
import { MetaStrip } from "../components/MetaStrip";
import { Panel } from "../components/Panel";
import { CountUp } from "../components/CountUp";
import { EmptyState, ErrorState, Loading } from "../components/StateViews";
import { fmtDetector, fmtInt, fmtTs } from "../lib/format";

export function AnomaliesPage() {
  const { datasets, ingested, current, select } = useIngestedDataset();
  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="page-title">Anomalies</h1>
          <p className="page-lede">Label-free detectors, replayed in time order.</p>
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
        className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"
        data-testid="detector-cards"
      >
        {r.detectors.map((d) => {
          const on = d.detector === detector;
          return (
            <button
              key={d.detector}
              type="button"
              onClick={() => setDetector(on ? "" : d.detector)}
              aria-pressed={on}
              className={`group relative overflow-hidden rounded-2xl border bg-white p-4 text-left transition-all duration-200 hover:-translate-y-0.5 hover:shadow-[0_12px_32px_-12px_rgba(12,12,13,0.18)] ${on ? "border-ink" : "border-line hover:border-neutral-300"}`}
            >
              <span
                aria-hidden
                className={`absolute inset-x-0 top-0 h-[3px] origin-left transition-transform duration-300 ${d.is_baseline ? "bg-neutral-300" : "bg-brand-600"} ${on ? "scale-x-100" : "scale-x-0 group-hover:scale-x-100"}`}
              />
              <span className="eyebrow block">
                per {d.unit_type}
                {d.is_baseline && (
                  <span className="ml-1.5 rounded-full bg-neutral-100 px-1.5 py-px tracking-normal text-neutral-500 normal-case">
                    baseline for comparison
                  </span>
                )}
              </span>
              <span className="mt-3 block font-display text-3xl font-semibold tracking-[-0.03em] text-ink">
                <CountUp value={d.anomalies} />
              </span>
              <span className="mt-1 block text-sm font-medium text-ink capitalize">{fmtDetector(d.detector)}</span>
              <span className="mt-1 line-clamp-2 block text-xs leading-relaxed text-neutral-500" title={d.description}>
                {d.description}
              </span>
            </button>
          );
        })}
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
      ([u, n]): [string, string, string] => [`${u}s scored`, fmtInt(n), "after warm-up"],
    ),
    ["Warm-up", r.warmup_end ? fmtTs(r.warmup_end) : "—", r.warmup],
    ["Config", r.config_hash, `templates ${r.template_config_hash}`],
    ["Run", fmtTs(r.generated_at), `${r.duration_s.toFixed(1)} s`],
  ];
  return <MetaStrip facts={facts} />;
}

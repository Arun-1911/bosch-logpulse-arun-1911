import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError } from "../api/client";
import type { Forecast, Precursor, PredictionRun } from "../api/types";
import { DatasetTabs, useIngestedDataset } from "../components/DatasetTabs";
import { Panel } from "../components/Panel";
import { PredictionEvaluationView } from "../components/prediction/PredictionEvaluationView";
import { RiskChart } from "../components/prediction/RiskChart";
import { EmptyState, ErrorState, Loading } from "../components/StateViews";
import { fmtDuration, fmtInt, fmtPct, fmtTs } from "../lib/format";

const PAGE = 20;

export function PredictionPage() {
  const { datasets, ingested, current, select } = useIngestedDataset();
  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">
            Prediction &amp; risk
          </h1>
          <p className="text-sm text-slate-500">
            Warnings issued in a time-ordered replay, using only what was known
            at the time. The risk index ranks a score against earlier scores; it
            is not a probability.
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
      {current && <DatasetPrediction key={current} datasetId={current} />}
    </section>
  );
}

function DatasetPrediction({ datasetId }: { datasetId: string }) {
  const run = useQuery({
    queryKey: ["prediction-run", datasetId],
    queryFn: ({ signal }) => api.predictionRun(datasetId, signal),
    retry: false,
  });
  if (run.isPending) return <Loading label="Loading prediction run…" />;
  if (run.isError) {
    if (run.error instanceof ApiError && run.error.status === 404)
      return (
        <EmptyState title="No forecasts yet">{run.error.message}</EmptyState>
      );
    return <ErrorState error={run.error} onRetry={() => run.refetch()} />;
  }
  const r = run.data;
  const system = r.horizon_s !== null;
  return (
    <div className="space-y-6" data-testid={`prediction-${datasetId}`}>
      <RunFacts r={r} />
      {system && (
        <Panel
          title="Risk index over time"
          subtitle="One point per hour with data; opens on the last 14 days, drag the slider for the rest. Breaks are collection gaps or the warm-up before enough scores exist."
        >
          <RiskPanel datasetId={datasetId} />
        </Panel>
      )}
      <Panel
        title="Warnings"
        subtitle={
          system
            ? "Each warning with the features that pushed its score up (standardised value × model weight)."
            : "Each warning with the phase timing that crossed its threshold while the build was still running."
        }
      >
        <WarningsTable datasetId={datasetId} system={system} />
      </Panel>
      {system && (
        <Panel
          title="Precursor templates"
          subtitle="Retrospective screen over the whole log. It describes the data; the forecasts above never used it."
        >
          <PrecursorTable rows={r.precursors} />
        </Panel>
      )}
      <Panel
        title="Evaluation"
        subtitle="Computed by logpulse evaluate-prediction. Forecasting never reads the labels."
      >
        <PredictionEvaluationView datasetId={datasetId} />
      </Panel>
    </div>
  );
}

function RunFacts({ r }: { r: PredictionRun }) {
  const facts: [string, string, string][] = [
    [
      "Forecasts",
      fmtInt(r.forecasts),
      r.first_forecast_at
        ? `from ${fmtTs(r.first_forecast_at)}`
        : "none scored",
    ],
    [
      "Warnings",
      fmtInt(r.warnings),
      r.retrains > 0
        ? `${fmtInt(r.retrains)} model fits`
        : "detector threshold crossings",
    ],
    [
      "Target events",
      fmtInt(r.target_events),
      r.base_rate === null
        ? "base rate —"
        : `base rate ${fmtPct(r.base_rate, 2)}`,
    ],
    [
      "Config",
      r.config_hash,
      `${r.horizon_s === null ? "until the build ends" : `horizon ${fmtDuration(r.horizon_s)}`} · ${r.duration_s.toFixed(1)} s`,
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
      <p className="text-xs text-slate-700">
        <span className="font-medium">Target: </span>
        {r.target_definition}
      </p>
      <p className="text-xs text-slate-600">{r.method}</p>
      {r.notes.length > 0 && (
        <ul className="space-y-0.5 text-xs text-slate-500">
          {r.notes.map((n) => (
            <li key={n}>• {n}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function RiskPanel({ datasetId }: { datasetId: string }) {
  const q = useQuery({
    queryKey: ["risk", datasetId],
    queryFn: ({ signal }) => api.risk(datasetId, signal),
  });
  if (q.isPending) return <Loading label="Loading risk index…" />;
  if (q.isError)
    return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (q.data.points.length === 0)
    return <p className="p-4 text-sm text-slate-500">No scored hours.</p>;
  return <RiskChart series={q.data} />;
}

/** Feature names already carry their template id, e.g. "T3 last 6h". */
const fmtFeature = (d: { feature: string }) => d.feature.replaceAll("_", " ");
const fmtValue = (v: number) =>
  Number.isInteger(v) ? fmtInt(v) : v.toFixed(2);

function WarningsTable({
  datasetId,
  system,
}: {
  datasetId: string;
  system: boolean;
}) {
  const [offset, setOffset] = useState(0);
  const q = useQuery({
    queryKey: ["forecasts", datasetId, offset],
    queryFn: ({ signal }) =>
      api.forecasts(datasetId, { limit: PAGE, offset }, signal),
    placeholderData: (prev) => prev,
  });
  if (q.isPending) return <Loading label="Loading warnings…" />;
  if (q.isError)
    return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (q.data.total === 0)
    return (
      <p className="p-4 text-sm text-slate-500">No warnings were issued.</p>
    );
  return (
    <div className="space-y-2">
      <div className="overflow-x-auto">
        <table
          className="w-full text-left text-xs"
          data-testid="warnings-table"
        >
          <thead className="text-slate-500">
            <tr>
              <th className="py-1 pr-2 font-medium">Issued at</th>
              <th className="py-1 pr-2 font-medium">
                {system ? "Scope" : "VM instance"}
              </th>
              <th className="py-1 pr-2 text-right font-medium">
                {system ? "Risk index" : "Score"}
              </th>
              <th className="py-1 pr-2 font-medium">
                {system ? "Top drivers" : "Phase timing"}
              </th>
              <th className="py-1 font-medium">Evidence</th>
            </tr>
          </thead>
          <tbody>
            {q.data.items.map((f) => (
              <WarningRow
                key={`${f.scope_id}-${f.issued_at}`}
                f={f}
                system={system}
              />
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-between text-xs text-slate-500">
        <span>
          {offset + 1}–{Math.min(offset + PAGE, q.data.total)} of{" "}
          {fmtInt(q.data.total)}
        </span>
        <span className="space-x-2">
          <button
            type="button"
            disabled={offset === 0}
            onClick={() => setOffset(offset - PAGE)}
            className="text-sky-700 disabled:text-slate-300"
          >
            Previous
          </button>
          <button
            type="button"
            disabled={offset + PAGE >= q.data.total}
            onClick={() => setOffset(offset + PAGE)}
            className="text-sky-700 disabled:text-slate-300"
          >
            Next
          </button>
        </span>
      </div>
    </div>
  );
}

function WarningRow({ f, system }: { f: Forecast; system: boolean }) {
  const drivers = system
    ? f.drivers.filter((d) => d.contribution > 0).slice(0, 3)
    : f.drivers;
  return (
    <tr className="border-t border-slate-100 align-top tabular-nums">
      <td className="py-1 pr-2 whitespace-nowrap">{fmtTs(f.issued_at)}</td>
      <td className="py-1 pr-2">
        <code className="text-[11px]">
          {system ? f.scope_id : f.scope_id.slice(0, 8)}
        </code>
      </td>
      <td className="py-1 pr-2 text-right">
        {system
          ? (f.risk_index?.toFixed(1) ?? "—")
          : (f.score?.toFixed(1) ?? "—")}
      </td>
      <td className="py-1 pr-2">
        {drivers.length === 0
          ? "—"
          : drivers.map((d) => (
              <span key={`${d.feature}-${d.template_id}`} className="block">
                {fmtFeature(d)} ={" "}
                {system ? fmtValue(d.value) : fmtDuration(d.value)}
                {system && (
                  <span className="text-slate-400">
                    {" "}
                    (+{d.contribution.toFixed(2)})
                  </span>
                )}
              </span>
            ))}
      </td>
      <td className="py-1 text-slate-600">
        {f.evidence.slice(0, 3).map((e) => (
          <span
            key={`${e.kind}-${e.ref}-${e.note}`}
            className="block break-all"
          >
            <span className="text-slate-400">{e.kind}</span> {e.note || e.ref}
          </span>
        ))}
      </td>
    </tr>
  );
}

function PrecursorTable({ rows }: { rows: Precursor[] }) {
  if (rows.length === 0)
    return (
      <p className="p-4 text-sm text-slate-500">
        No template passed the screen (q ≤ 0.05 after Benjamini–Hochberg).
      </p>
    );
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs" data-testid="precursor-table">
        <caption className="mb-1 text-left text-slate-500">
          Quiet hours containing the template that were followed by a
          severe-activity onset, against other quiet hours. One-sided Fisher
          exact test, Benjamini–Hochberg q.
        </caption>
        <thead className="text-slate-500">
          <tr>
            <th className="py-1 pr-2 font-medium">Template</th>
            <th className="py-1 pr-2 text-right font-medium">
              Followed / present
            </th>
            <th className="py-1 pr-2 text-right font-medium">Relative risk</th>
            <th className="py-1 text-right font-medium">q</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((p) => (
            <tr
              key={p.template_id}
              className="border-t border-slate-100 align-top tabular-nums"
            >
              <td className="py-1 pr-2">
                <code className="mr-1 text-[11px] text-slate-700">
                  {p.template_id}
                </code>
                <span className="break-all text-slate-600">{p.template}</span>
              </td>
              <td className="py-1 pr-2 text-right whitespace-nowrap">
                {p.followed}/{p.present}
              </td>
              <td className="py-1 pr-2 text-right whitespace-nowrap">
                {p.relative_risk === null
                  ? "unbounded"
                  : `${p.relative_risk.toFixed(1)}×`}
              </td>
              <td className="py-1 text-right">
                {p.q_value < 0.001 ? "<0.001" : p.q_value.toFixed(3)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

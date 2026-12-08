import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { ApiError, api } from "../api/client";
import type { DatasetInfo } from "../api/types";
import { EmptyState, ErrorState, Loading } from "../components/StateViews";

const fmt = new Intl.NumberFormat("en-US");

export function OverviewPage() {
  const health = useQuery({ queryKey: ["health"], queryFn: ({ signal }) => api.health(signal) });
  const datasets = useQuery({ queryKey: ["datasets"], queryFn: ({ signal }) => api.datasets(signal) });
  const ingested = datasets.data?.filter((d) => d.ingested) ?? [];

  return (
    <section className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-slate-900">System overview</h1>
        <p className="text-sm text-slate-500">
          Backend status and, for each dataset, what every pipeline stage stored. Datasets are analysed
          separately and never pooled.
        </p>
      </header>
      {health.isPending && <Loading label="Checking backend…" />}
      {health.isError && <ErrorState error={health.error} onRetry={() => health.refetch()} />}
      {health.data && (
        <dl className="grid gap-4 sm:grid-cols-3">
          <Stat label="API status" value={health.data.status} tone={health.data.status === "ok" ? "good" : "warn"} />
          <Stat label="Database" value={health.data.database} tone={health.data.database === "ready" ? "good" : "warn"} />
          <Stat label="API version" value={health.data.version} />
          {health.data.detail && <p className="text-sm text-amber-700 sm:col-span-3">{health.data.detail}</p>}
        </dl>
      )}
      {datasets.isPending && <Loading label="Loading datasets…" />}
      {datasets.isError && <ErrorState error={datasets.error} onRetry={() => datasets.refetch()} />}
      {datasets.data && ingested.length === 0 && (
        <EmptyState title="No dataset ingested yet">
          Run <code>scripts\setup.ps1</code> (or <code>logpulse ingest all</code> and the later stages).
        </EmptyState>
      )}
      {ingested.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-2">
          {ingested.map((d) => (
            <DatasetCard key={d.dataset_id} dataset={d} />
          ))}
        </div>
      )}
    </section>
  );
}

/** One query per stage; a stage that has not been run yet (404) shows the command that runs it. */
function useStage<T>(key: string, ds: string, fn: (ds: string, signal?: AbortSignal) => Promise<T>) {
  return useQuery({ queryKey: [key, ds], queryFn: ({ signal }) => fn(ds, signal), retry: false });
}

function DatasetCard({ dataset }: { dataset: DatasetInfo }) {
  const ds = dataset.dataset_id;
  const overview = useStage("overview", ds, api.overview);
  const detection = useStage("detection-run", ds, api.detectionRun);
  const correlation = useStage("correlation-run", ds, api.correlationRun);
  const prediction = useStage("prediction-run", ds, api.predictionRun);
  const rca = useStage("rca-run", ds, api.rcaRun);
  const q = `?ds=${encodeURIComponent(ds)}`;
  const anomalies = detection.data?.detectors
    .filter((d) => !d.is_baseline)
    .reduce((n, d) => n + d.anomalies, 0);

  return (
    <article className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm" data-testid={`overview-${ds}`}>
      <h2 className="font-semibold text-slate-900">{dataset.name}</h2>
      <p className="text-xs text-slate-500">{dataset.domain}</p>
      <ul className="mt-4 divide-y divide-slate-100 text-sm">
        <Row title="Events" to={`/explore${q}`} query={overview} command={`logpulse analyse ${ds}`}>
          {(o) => (
            <>
              {fmt.format(o.events)} events, {fmt.format(o.template_count)} templates
              {o.first_ts && o.last_ts && (
                <span className="text-slate-500">
                  {" "}
                  · {o.first_ts.slice(0, 10)} to {o.last_ts.slice(0, 10)}
                </span>
              )}
            </>
          )}
        </Row>
        <Row title="Anomalies" to={`/anomalies${q}`} query={detection} command={`logpulse detect ${ds}`}>
          {() => <>{fmt.format(anomalies ?? 0)} from the label-free detectors</>}
        </Row>
        <Row title="Incidents" to={`/incidents${q}`} query={correlation} command={`logpulse correlate ${ds}`}>
          {(c) => (
            <>
              {fmt.format(c.incidents)} incidents ({fmt.format(c.multi_anomaly_incidents)} with several anomalies)
            </>
          )}
        </Row>
        <Row title="Early warnings" to={`/risk${q}`} query={prediction} command={`logpulse predict ${ds}`}>
          {(p) => (
            <>
              {fmt.format(p.warnings)} warnings from {fmt.format(p.forecasts)} forecasts
            </>
          )}
        </Row>
        <Row title="Root causes" to={`/root-cause${q}`} query={rca} command={`logpulse rca ${ds}`}>
          {(r) => (
            <>
              {fmt.format(r.explained)} of {fmt.format(r.incidents)} incidents with a supported hypothesis,{" "}
              {fmt.format(r.recommendations)} recommendations
            </>
          )}
        </Row>
      </ul>
      <Link to={`/advisor${q}`} className="mt-4 inline-block text-sm text-sky-700 hover:underline">
        Ask the advisor about {dataset.name} →
      </Link>
    </article>
  );
}

function Row<T>({
  title,
  to,
  query,
  command,
  children,
}: {
  title: string;
  to: string;
  query: { data?: T; isPending: boolean; error: unknown; refetch: () => unknown };
  command: string;
  children: (data: T) => ReactNode;
}) {
  const notRun = query.error instanceof ApiError && query.error.status === 404;
  return (
    <li className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 py-2">
      <Link to={to} className="w-28 shrink-0 font-medium text-sky-700 hover:underline">
        {title}
      </Link>
      <span className="min-w-0 flex-1 text-slate-700">
        {query.isPending && <span className="text-slate-400">loading…</span>}
        {notRun && (
          <span className="text-slate-500">
            not run yet: <code>{command}</code>
          </span>
        )}
        {query.error != null && !notRun && (
          <span className="text-red-700" role="alert">
            could not load ({query.error instanceof Error ? query.error.message : "error"}){" "}
            <button type="button" className="underline" onClick={() => query.refetch()}>
              retry
            </button>
          </span>
        )}
        {query.data !== undefined && children(query.data)}
      </span>
    </li>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: "good" | "warn" }) {
  const color = tone === "good" ? "text-emerald-700" : tone === "warn" ? "text-amber-700" : "text-slate-900";
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <dt className="text-xs uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className={`mt-1 text-lg font-semibold ${color}`}>{value}</dd>
    </div>
  );
}

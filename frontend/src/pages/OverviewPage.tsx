import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { ApiError, api } from "../api/client";
import type { DatasetInfo } from "../api/types";
import { CountUp } from "../components/CountUp";
import { SpotlightCard } from "../components/SpotlightCard";
import { EmptyState, ErrorState, Loading } from "../components/StateViews";

const fmt = new Intl.NumberFormat("en-US");

export function OverviewPage() {
  const health = useQuery({ queryKey: ["health"], queryFn: ({ signal }) => api.health(signal) });
  const datasets = useQuery({ queryKey: ["datasets"], queryFn: ({ signal }) => api.datasets(signal) });
  const ingested = datasets.data?.filter((d) => d.ingested) ?? [];

  return (
    <section className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow">Predictive incident intelligence</p>
          <h1 className="page-title mt-2">System overview</h1>
        </div>
        {health.data && (
          <dl className="flex flex-wrap items-center gap-2">
            <Stat label="API" value={health.data.status} tone={health.data.status === "ok" ? "good" : "warn"} />
            <Stat label="Database" value={health.data.database} tone={health.data.database === "ready" ? "good" : "warn"} />
            <Stat label="Version" value={health.data.version} />
          </dl>
        )}
      </header>
      {health.data?.detail && <p className="text-sm text-amber-700">{health.data.detail}</p>}
      {health.isPending && <Loading label="Checking backend…" />}
      {health.isError && <ErrorState error={health.error} onRetry={() => health.refetch()} />}
      {datasets.isPending && <Loading label="Loading datasets…" />}
      {datasets.isError && <ErrorState error={datasets.error} onRetry={() => datasets.refetch()} />}
      {datasets.data && ingested.length === 0 && (
        <EmptyState title="No dataset ingested yet">
          Run <code>scripts\setup.ps1</code> (or <code>logpulse ingest all</code> and the later stages).
        </EmptyState>
      )}
      {ingested.length > 0 && (
        <div className="grid gap-5 lg:grid-cols-2">
          {ingested.map((d, i) => (
            <DatasetCard key={d.dataset_id} dataset={d} index={i} />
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

function DatasetCard({ dataset, index }: { dataset: DatasetInfo; index: number }) {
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
    <SpotlightCard
      className="animate-rise p-6"
      style={{ animationDelay: `${index * 80}ms` }}
      data-testid={`overview-${ds}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="font-display text-lg font-semibold tracking-[-0.01em]">{dataset.name}</h2>
          <p className="mt-0.5 text-xs text-neutral-500">{dataset.domain}</p>
        </div>
        <Link
          to={`/advisor${q}`}
          className="shrink-0 rounded-full border border-line px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-brand-600 hover:text-brand-700"
        >
          Ask the advisor →
        </Link>
      </div>
      <dl className="mt-6 grid grid-cols-3 gap-px overflow-hidden rounded-xl border border-line bg-line">
        <Kpi label="Events" value={overview.data?.events} />
        <Kpi label="Anomalies" value={detection.data ? anomalies : undefined} />
        <Kpi label="Incidents" value={correlation.data?.incidents} accent />
      </dl>
      <ul className="mt-6 ml-1 text-sm">
        <Row title="Events" to={`/explore${q}`} query={overview} command={`logpulse analyse ${ds}`}>
          {(o) => (
            <>
              {fmt.format(o.events)} events, {fmt.format(o.template_count)} templates
              {o.first_ts && o.last_ts && (
                <span className="text-neutral-500">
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
    </SpotlightCard>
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
    <li className="relative flex flex-wrap items-baseline gap-x-4 gap-y-1 border-l border-line py-2 pl-5">
      <span
        aria-hidden
        className={`absolute top-[15px] -left-[4.5px] size-2 rounded-full ring-4 ring-white ${query.data !== undefined ? "bg-brand-600" : "bg-neutral-300"}`}
      />
      <Link to={to} className="w-28 shrink-0 font-medium text-ink transition-colors hover:text-brand-700">
        {title}
      </Link>
      <span className="min-w-0 flex-1 text-neutral-600">
        {query.isPending && <span className="text-neutral-400">loading…</span>}
        {notRun && (
          <span className="text-neutral-500">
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
  const dot = tone === "good" ? "bg-emerald-500" : tone === "warn" ? "bg-amber-500" : "bg-neutral-300";
  return (
    <div className="flex items-center gap-2 rounded-full border border-line bg-white py-1.5 pr-3.5 pl-3 text-xs">
      <span aria-hidden className={`size-1.5 rounded-full ${dot}`} />
      <dt className="text-neutral-500">{label}</dt>
      <dd className="font-medium text-ink">{value}</dd>
    </div>
  );
}

function Kpi({ label, value, accent }: { label: string; value: number | undefined; accent?: boolean }) {
  return (
    <div className="bg-white px-4 py-3.5">
      <dt className="eyebrow">{label}</dt>
      <dd className={`mt-1.5 font-display text-2xl font-semibold tracking-[-0.02em] ${accent ? "text-brand-600" : "text-ink"}`}>
        {value === undefined ? <span className="text-neutral-300">—</span> : <CountUp value={value} />}
      </dd>
    </div>
  );
}

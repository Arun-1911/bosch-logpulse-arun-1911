import { useQuery } from "@tanstack/react-query";
import { KpiGrid } from "../components/KpiGrid";
import { Notes } from "../components/Notes";
import { useState } from "react";
import { api, ApiError } from "../api/client";
import type { DatasetOverview, VolumeSeries } from "../api/types";
import { DatasetTabs, useIngestedDataset } from "../components/DatasetTabs";
import { Panel } from "../components/Panel";
import { BarList } from "../components/explore/BarList";
import { TemplateAccuracy } from "../components/explore/TemplateAccuracy";
import { TemplatesTable } from "../components/explore/TemplatesTable";
import { VolumeChart } from "../components/explore/VolumeChart";
import { EmptyState, ErrorState, Loading } from "../components/StateViews";
import { fmtDuration, fmtInt, fmtPct, fmtTs } from "../lib/format";

export function ExplorePage() {
  const { datasets, ingested, current, select } = useIngestedDataset();

  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="page-title">Explore</h1>
          <p className="page-lede">Templates and event volume, from stored events only.</p>
        </div>
        <DatasetTabs ingested={ingested} current={current} onSelect={select} />
      </header>
      {datasets.isPending && <Loading label="Loading datasets…" />}
      {datasets.isError && <ErrorState error={datasets.error} onRetry={() => datasets.refetch()} />}
      {datasets.data && ingested.length === 0 && (
        <EmptyState title="No dataset ingested yet">
          Run <code>logpulse ingest all</code>, then <code>logpulse analyse all</code>.
        </EmptyState>
      )}
      {current && <DatasetExplorer key={current} datasetId={current} />}
    </section>
  );
}

function DatasetExplorer({ datasetId }: { datasetId: string }) {
  const overview = useQuery({
    queryKey: ["overview", datasetId],
    queryFn: ({ signal }) => api.overview(datasetId, signal),
    retry: false,
  });
  const run = useQuery({ queryKey: ["template-run", datasetId], queryFn: ({ signal }) => api.templateRun(datasetId, signal), retry: false });
  if (overview.isPending) return <Loading label="Loading analytics…" />;
  if (overview.isError) {
    if (overview.error instanceof ApiError && overview.error.status === 404)
      return <EmptyState title="Not analysed yet">{overview.error.message}</EmptyState>;
    return <ErrorState error={overview.error} onRetry={() => overview.refetch()} />;
  }
  const o = overview.data;
  return (
    <div className="space-y-6" data-testid={`explore-${datasetId}`}>
      <Facts o={o} />
      <Notes>
        {o.notes.map((n) => (
          <li key={n}>• {n}</li>
        ))}
      </Notes>
      <Panel title="Event volume over time" subtitle={`Events per ${fmtDuration(o.bin_seconds)} bin, one panel per level (each with its own scale). Gaps are periods with no log lines.`}>
        <VolumePanel datasetId={datasetId} />
      </Panel>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <BarList dist={o.levels} total={o.events} colorByValue />
        {o.distributions.map((d) => (
          <BarList key={d.dimension} dist={d} total={o.events} />
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Sessions and requests" subtitle="Durations are last minus first log timestamp per key (derived).">
          <SessionsTable o={o} />
        </Panel>
        <Panel title="Largest gaps between consecutive events" subtitle="Collection gaps, not necessarily outages.">
          <GapsTable o={o} />
        </Panel>
      </div>
      <Panel
        title="Templates"
        subtitle={
          run.data
            ? `${fmtInt(run.data.template_count)} templates from ${fmtInt(run.data.events_mined)} events (${run.data.config_name}, ${run.data.duration_s}s). ${run.data.method}`
            : undefined
        }
      >
        <TemplatesTable datasetId={datasetId} />
      </Panel>
      <Panel title="Template accuracy" subtitle="Grouping accuracy (GA) and F1 grouping accuracy (FGA) against the LogHub 2k annotations.">
        <TemplateAccuracy datasetId={datasetId} />
      </Panel>
    </div>
  );
}

function Facts({ o }: { o: DatasetOverview }) {
  const facts: [string, string, string?][] = [
    ["Events", fmtInt(o.events), "continuation lines not counted"],
    ["First event", fmtTs(o.first_ts)],
    ["Last event", fmtTs(o.last_ts)],
    ["Span", fmtDuration(o.span_s), `${fmtInt(o.active_bins)} of ${fmtInt(o.total_bins)} bins have events`],
    ["ERROR + CRITICAL", fmtPct(o.error_share, 2), "logger severity, not labels"],
    ["Templates", fmtInt(o.template_count), `${o.templates_for_90pct} cover 90% of events`],
    ["Seen once", fmtInt(o.singleton_templates), "templates with a single event"],
  ];
  return (
    <KpiGrid facts={facts} />
  );
}

function VolumePanel({ datasetId }: { datasetId: string }) {
  const [asTable, setAsTable] = useState(false);
  const q = useQuery({ queryKey: ["volume", datasetId], queryFn: ({ signal }) => api.volume(datasetId, signal) });
  if (q.isPending) return <Loading label="Loading volume…" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  return (
    <div>
      <div className="mb-2 flex justify-end">
        <button type="button" onClick={() => setAsTable(!asTable)} className="text-xs font-medium text-ink hover:text-brand-700">
          {asTable ? "Show chart" : "Show busiest bins as a table"}
        </button>
      </div>
      {asTable ? <BusiestBins series={q.data} /> : <VolumeChart series={q.data} />}
    </div>
  );
}

function BusiestBins({ series }: { series: VolumeSeries }) {
  const rows = series.points
    .map((p) => ({ ts: p.ts, total: Object.values(p.counts).reduce((a, b) => a + b, 0), counts: p.counts }))
    .sort((a, b) => b.total - a.total)
    .slice(0, 20);
  return (
    <table className="w-full text-left text-xs" data-testid="busiest-bins">
      <caption className="mb-1 text-left text-neutral-500">The 20 busiest bins</caption>
      <thead className="text-neutral-500">
        <tr>
          <th className="py-1 pr-2 font-medium">Bin start</th>
          <th className="py-1 pr-2 text-right font-medium">Total</th>
          {series.levels.map((l) => (
            <th key={l} className="py-1 pr-2 text-right font-medium">
              {l}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.ts} className="border-t border-neutral-100 tabular-nums">
            <td className="py-1 pr-2">{fmtTs(r.ts)}</td>
            <td className="py-1 pr-2 text-right">{fmtInt(r.total)}</td>
            {series.levels.map((l) => (
              <td key={l} className="py-1 pr-2 text-right">
                {fmtInt(r.counts[l] ?? 0)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function SessionsTable({ o }: { o: DatasetOverview }) {
  if (o.sessions.length === 0)
    return <p className="text-sm text-neutral-500">This dataset has no session or request identifiers.</p>;
  return (
    <table className="w-full text-left text-xs">
      <thead className="text-neutral-500">
        <tr>
          <th className="py-1 pr-2 font-medium">Key</th>
          <th className="py-1 pr-2 text-right font-medium">Count</th>
          <th className="py-1 pr-2 text-right font-medium">Events p50 / p90 / max</th>
          <th className="py-1 text-right font-medium">Duration p50 / p90 / max</th>
        </tr>
      </thead>
      <tbody>
        {o.sessions.map((s) => (
          <tr key={s.key} className="border-t border-neutral-100 tabular-nums">
            <td className="py-1 pr-2">
              {s.key === "session_id" ? "VM instance" : s.key === "request_id" ? "Request" : s.key}
              {s.multi_file > 0 && <span className="block text-[11px] text-neutral-400">{s.multi_file} span several files</span>}
            </td>
            <td className="py-1 pr-2 text-right">{fmtInt(s.sessions)}</td>
            <td className="py-1 pr-2 text-right">
              {s.events_per_session.p50} / {s.events_per_session.p90} / {s.events_per_session.max}
            </td>
            <td className="py-1 text-right">
              {fmtDuration(s.duration_s.p50)} / {fmtDuration(s.duration_s.p90)} / {fmtDuration(s.duration_s.max)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function GapsTable({ o }: { o: DatasetOverview }) {
  return (
    <table className="w-full text-left text-xs">
      <thead className="text-neutral-500">
        <tr>
          <th className="py-1 pr-2 font-medium">From</th>
          <th className="py-1 pr-2 font-medium">To</th>
          <th className="py-1 text-right font-medium">Gap</th>
        </tr>
      </thead>
      <tbody>
        {o.largest_gaps.map((g) => (
          <tr key={g.after_seq} className="border-t border-neutral-100 tabular-nums" title={`events ${g.before_seq} → ${g.after_seq}`}>
            <td className="py-1 pr-2">{fmtTs(g.start_ts)}</td>
            <td className="py-1 pr-2">{fmtTs(g.end_ts)}</td>
            <td className="py-1 text-right">{fmtDuration(g.seconds)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

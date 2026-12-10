import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "../../api/client";
import { fmtDetector, fmtTs } from "../../lib/format";
import { ErrorState, Loading } from "../StateViews";
import { SeverityBadge } from "./AnomalyTable";

const fmtMetric = (k: string, v: number) =>
  k.endsWith("_s")
    ? `${v.toFixed(2)} s`
    : Number.isInteger(v)
      ? String(v)
      : v.toFixed(3);

export function AnomalyDetailPanel({
  datasetId,
  anomalyId,
  onClose,
}: {
  datasetId: string;
  anomalyId: string;
  onClose: () => void;
}) {
  const q = useQuery({
    queryKey: ["anomaly", datasetId, anomalyId],
    queryFn: ({ signal }) => api.anomaly(datasetId, anomalyId, signal),
  });
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (q.data)
      ref.current?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
  }, [q.data]);
  if (q.isPending) return <Loading label="Loading anomaly…" />;
  if (q.isError)
    return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const { anomaly: a, events } = q.data;
  const refs = a.evidence.filter(
    (e) => e.kind !== "metric" && e.kind !== "event",
  );
  return (
    <section
      ref={ref}
      className="rounded-2xl border border-line bg-white p-5 shadow-[0_8px_30px_-12px_rgba(12,12,13,0.12)]"
      data-testid="anomaly-detail"
      aria-label="Anomaly detail"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs text-neutral-500">
            {fmtDetector(a.detector)} · {a.unit_type}{" "}
            <code className="text-[11px]">{a.unit_id}</code>
          </p>
          <h3 className="font-semibold text-ink">
            {a.title} <SeverityBadge severity={a.severity} />
          </h3>
          <p className="text-sm text-neutral-600">{a.summary}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="text-xs font-medium text-ink hover:text-brand-700"
        >
          Close
        </button>
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-4">
        <dt className="text-neutral-500">Span</dt>
        <dd className="tabular-nums sm:col-span-3">
          {fmtTs(a.start_ts)} → {fmtTs(a.end_ts)}
        </dd>
        <dt className="text-neutral-500">Would have fired at</dt>
        <dd className="tabular-nums sm:col-span-3">
          {fmtTs(a.detected_at)} (time-ordered replay)
        </dd>
        <dt className="text-neutral-500">Score / threshold</dt>
        <dd className="tabular-nums sm:col-span-3">
          {a.score.toFixed(2)} / {a.threshold.toFixed(2)}{" "}
          <span className="text-neutral-400">
            (detector score, not a probability)
          </span>
        </dd>
      </dl>
      {Object.keys(a.metrics).length > 0 && (
        <>
          <h4 className="mt-3 text-xs font-medium text-neutral-700">
            Metrics{" "}
            <span className="font-normal text-neutral-500">
              (observed vs. a baseline from earlier data; values in seconds are
              derived from log timestamps)
            </span>
          </h4>
          <table className="mt-1 text-xs">
            <tbody>
              {Object.entries(a.metrics).map(([k, v]) => (
                <tr key={k} className="border-t border-neutral-100">
                  <th
                    scope="row"
                    className="py-0.5 pr-4 text-left font-normal text-neutral-600"
                  >
                    {k}
                  </th>
                  <td className="py-0.5 text-right tabular-nums">
                    {fmtMetric(k, v)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {refs.length > 0 && (
        <ul className="mt-3 text-xs text-neutral-600">
          {refs.map((e) => (
            <li key={`${e.kind}:${e.ref}`}>
              {e.kind} <code>{e.ref}</code>{" "}
              {e.note && <span className="text-neutral-400">— {e.note}</span>}
            </li>
          ))}
        </ul>
      )}
      <h4 className="mt-3 text-xs font-medium text-neutral-700">
        Evidence log lines ({events.length})
      </h4>
      {events.length === 0 ? (
        <p className="text-xs text-neutral-500">
          No individual lines are attached to this finding.
        </p>
      ) : (
        <div className="mt-1 max-h-72 overflow-auto rounded border border-line bg-white">
          <table className="w-full text-left font-mono text-[11px]">
            <tbody>
              {events.map((e) => (
                <tr
                  key={e.event_seq}
                  className="border-t border-neutral-100 align-top"
                  title={`${e.source_file}:${e.line_no}`}
                >
                  <td className="px-2 py-0.5 whitespace-nowrap text-neutral-500">
                    {fmtTs(e.ts)}
                  </td>
                  <td className="px-2 py-0.5 text-neutral-500">{e.level}</td>
                  <td className="px-2 py-0.5 break-all">{e.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

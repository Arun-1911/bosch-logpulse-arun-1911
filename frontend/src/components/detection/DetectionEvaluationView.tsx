import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../../api/client";
import type { DetectorScore, DetectorSummary, FalsePositive } from "../../api/types";
import { fmtDetector, fmtDuration, fmtRate, fmtTs } from "../../lib/format";
import { EmptyState, ErrorState, Loading } from "../StateViews";

const per1000 = (s: DetectorScore) =>
  s.alert_rate.value === null
    ? "—"
    : `${(s.alert_rate.value * 1000).toFixed(1)} (${s.alert_rate.k}/${s.alert_rate.n})`;

export function DetectionEvaluationView({
  datasetId,
  detectors,
}: {
  datasetId: string;
  detectors: DetectorSummary[];
}) {
  const q = useQuery({
    queryKey: ["detection-evaluation", datasetId],
    queryFn: ({ signal }) => api.detectionEvaluation(datasetId, signal),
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
  const baseline = new Set(
    detectors.filter((d) => d.is_baseline).map((d) => d.detector),
  );
  const hasEpisodes = ev.scores.some((s) => s.episode_recall);
  const hasCheckpoints = ev.scores.some(
    (s) => Object.keys(s.recall_at_checkpoint).length > 0,
  );
  return (
    <div className="space-y-4" data-testid="detection-evaluation">
      <ul className="space-y-0.5 text-xs text-slate-600">
        {Object.entries(ev.protocols).map(([p, text]) => (
          <li key={p}>
            <span className="font-semibold text-slate-800">{p}</span>: {text}
          </li>
        ))}
        {ev.warmup_end && (
          <li>
            Warm-up ended {fmtTs(ev.warmup_end)}; nothing before it is scored.
          </li>
        )}
      </ul>
      <div className="overflow-x-auto">
        <table
          className="w-full text-left text-xs"
          data-testid="detector-scores"
        >
          <caption className="mb-1 text-left text-slate-500">
            Rates with 95% Clopper–Pearson intervals. Segments without labels
            show only an alert rate; those alerts are
            unverified, not false positives.
          </caption>
          <thead className="text-slate-500">
            <tr>
              <th className="py-1 pr-2 font-medium">Protocol</th>
              <th className="py-1 pr-2 font-medium">Segment</th>
              <th className="py-1 pr-2 font-medium">Detector</th>
              <th className="py-1 pr-2 text-right font-medium">Units</th>
              <th className="py-1 pr-2 text-right font-medium">Recall</th>
              <th className="py-1 pr-2 text-right font-medium">Precision</th>
              <th className="py-1 pr-2 text-right font-medium">F1</th>
              <th className="py-1 pr-2 text-right font-medium">
                Alerts per 1,000 non-positive units
              </th>
              <th className="py-1 pr-2 text-right font-medium">Median lead</th>
              {hasCheckpoints && (
                <th className="py-1 pr-2 font-medium">Recall by checkpoint</th>
              )}
              {hasEpisodes && (
                <th className="py-1 text-right font-medium">Episode recall</th>
              )}
            </tr>
          </thead>
          <tbody>
            {ev.scores.map((s) => (
              <tr
                key={`${s.protocol}:${s.segment}:${s.detector}`}
                className={`border-t border-slate-100 tabular-nums ${baseline.has(s.detector) ? "text-slate-500" : ""}`}
              >
                <td className="py-1 pr-2">{s.protocol}</td>
                <td className="py-1 pr-2">
                  {s.segment}
                  {!s.labelled && (
                    <span className="block text-[11px] text-slate-400">
                      no labels
                    </span>
                  )}
                </td>
                <td className="py-1 pr-2 whitespace-nowrap">
                  {fmtDetector(s.detector)}
                  {baseline.has(s.detector) && (
                    <span className="ml-1 rounded bg-slate-100 px-1 text-[10px]">
                      baseline
                    </span>
                  )}
                </td>
                <td className="py-1 pr-2 text-right">
                  {s.n_units.toLocaleString("en-US")}
                </td>
                <td className="py-1 pr-2 text-right whitespace-nowrap">
                  {fmtRate(s.recall)}
                </td>
                <td className="py-1 pr-2 text-right whitespace-nowrap">
                  {fmtRate(s.precision)}
                </td>
                <td className="py-1 pr-2 text-right">
                  {s.f1 === null ? "—" : s.f1.toFixed(3)}
                </td>
                <td className="py-1 pr-2 text-right whitespace-nowrap">
                  {per1000(s)}
                </td>
                <td className="py-1 pr-2 text-right">
                  {fmtDuration(s.median_lead_s)}
                </td>
                {hasCheckpoints && (
                  <td className="py-1 pr-2 min-w-48">
                    {Object.entries(s.recall_at_checkpoint)
                      .map(
                        ([k, v]) => `${k.replace("by_", "")} ${v.toFixed(2)}`,
                      )
                      .join(" · ") || "—"}
                  </td>
                )}
                {hasEpisodes && (
                  <td className="py-1 text-right whitespace-nowrap">
                    {fmtRate(s.episode_recall)}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {ev.labelled_units.length > 0 && (
        <div className="overflow-x-auto">
          <h3 className="text-sm font-medium text-slate-800">
            Labelled units ({ev.labelled_units.length})
          </h3>
          <table
            className="w-full text-left text-xs"
            data-testid="labelled-units"
          >
            <thead className="text-slate-500">
              <tr>
                <th className="py-1 pr-2 font-medium">Unit</th>
                <th className="py-1 pr-2 font-medium">Segment</th>
                <th className="py-1 pr-2 font-medium">Derived timings</th>
                <th className="py-1 font-medium">Flagged by (P1, lead time)</th>
              </tr>
            </thead>
            <tbody>
              {ev.labelled_units.map((u) => (
                <tr
                  key={u.unit_id}
                  className="border-t border-slate-100 align-top tabular-nums"
                >
                  <td className="py-1 pr-2 font-mono text-[11px]">
                    {u.unit_id}
                  </td>
                  <td className="py-1 pr-2">
                    {u.segment}
                    {!u.scored && (
                      <span className="block text-[11px] text-amber-700">
                        in warm-up, not scored
                      </span>
                    )}
                  </td>
                  <td className="py-1 pr-2">
                    {Object.entries(u.derived)
                      .map(([k, v]) => `${k} ${v.toFixed(1)}`)
                      .join(" · ") || "—"}
                  </td>
                  <td className="py-1">
                    {Object.entries(u.detections).length === 0
                      ? "missed"
                      : Object.entries(u.detections)
                          .map(
                            ([d, m]) =>
                              `${fmtDetector(d)} (${fmtDuration(m.lead_s ?? null)})`,
                          )
                          .join(", ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {ev.false_positives.length > 0 && <FalsePositives items={ev.false_positives} />}
      {ev.unlabelled_findings.length > 0 && (
        <div className="overflow-x-auto">
          <h3 className="text-sm font-medium text-slate-800">
            ERROR / CRITICAL lines in unlabelled segments
          </h3>
          <p className="text-xs text-slate-500">
            Reported for transparency; the labels say nothing about them.
          </p>
          <table className="w-full text-left text-xs">
            <tbody>
              {ev.unlabelled_findings.map((f) => (
                <tr
                  key={`${f.segment}:${f.template_id}:${f.level}`}
                  className="border-t border-slate-100 align-top tabular-nums"
                >
                  <td className="py-1 pr-2 whitespace-nowrap">{f.segment}</td>
                  <td className="py-1 pr-2">{f.level}</td>
                  <td className="py-1 pr-2 text-right">{f.count}</td>
                  <td className="py-1 font-mono text-[11px] break-all">
                    {f.template ?? "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ul className="space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
        {ev.notes.map((n) => (
          <li key={n}>• {n}</li>
        ))}
      </ul>
      <p className="text-[11px] text-slate-400">
        Detection config {ev.detection_config_hash} · templates{" "}
        {ev.template_config_hash} · evaluated {fmtTs(ev.generated_at)}
      </p>
    </div>
  );
}

/** Alerts on units the labels call normal, listed so each can be read; nothing here is hidden or tuned away. */
function FalsePositives({ items }: { items: FalsePositive[] }) {
  const windows = items.filter((f) => f.adjacent_to_positive !== null);
  const adjacent = windows.filter((f) => f.adjacent_to_positive).length;
  const byDetector = new Map<string, number>();
  for (const f of items) byDetector.set(f.detector, (byDetector.get(f.detector) ?? 0) + 1);
  return (
    <details className="text-xs" data-testid="false-positives">
      <summary className="cursor-pointer text-sm font-medium text-slate-800">
        False positives against the labels ({items.length}:{" "}
        {[...byDetector].map(([d, n]) => `${fmtDetector(d)} ${n}`).join(", ")})
      </summary>
      {windows.length > 0 && (
        <p className="mt-1 text-slate-600">
          {adjacent} of {windows.length} are in the hour right before or after a labelled alert hour.
        </p>
      )}
      <div className="mt-2 max-h-80 overflow-auto">
        <table className="w-full text-left">
          <thead className="text-slate-500">
            <tr>
              <th className="py-1 pr-2 font-medium">Detector</th>
              <th className="py-1 pr-2 font-medium">Unit</th>
              <th className="py-1 font-medium">What it flagged</th>
            </tr>
          </thead>
          <tbody>
            {items.map((f) => (
              <tr key={`${f.detector}-${f.unit_id}`} className="border-t border-slate-100 align-top">
                <td className="py-1 pr-2 whitespace-nowrap">{fmtDetector(f.detector)}</td>
                <td className="py-1 pr-2 font-mono text-[11px] whitespace-nowrap">
                  {f.unit_id.length > 19 ? f.unit_id.slice(0, 8) : f.unit_id.replace("T", " ")}
                  {f.adjacent_to_positive && <span className="block text-amber-700">next to an alert hour</span>}
                </td>
                <td className="py-1">{f.summary}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../../api/client";
import { fmtRate, fmtTs } from "../../lib/format";
import { EmptyState, ErrorState, Loading } from "../StateViews";

export function CorrelationEvaluationView({
  datasetId,
}: {
  datasetId: string;
}) {
  const q = useQuery({
    queryKey: ["correlation-evaluation", datasetId],
    queryFn: ({ signal }) => api.correlationEvaluation(datasetId, signal),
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
  const placed = Object.entries(ev.positive_incidents);
  return (
    <div className="space-y-3" data-testid="correlation-evaluation">
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <caption className="mb-1 text-left text-slate-500">
            95% Clopper–Pearson intervals. Unlabelled segments are not scored.
          </caption>
          <thead className="text-slate-500">
            <tr>
              <th className="py-1 pr-2 font-medium">Segment</th>
              <th className="py-1 pr-2 text-right font-medium">Anomalies</th>
              <th className="py-1 pr-2 text-right font-medium">Incidents</th>
              <th className="py-1 pr-2 text-right font-medium">
                Anomalies per incident
              </th>
              <th className="py-1 pr-2 text-right font-medium">
                Incidents matching a label
              </th>
              <th className="py-1 text-right font-medium">
                Labelled positives covered
              </th>
            </tr>
          </thead>
          <tbody>
            {ev.scores.map((s) => (
              <tr
                key={s.segment}
                className="border-t border-slate-100 tabular-nums"
              >
                <td className="py-1 pr-2">
                  {s.segment}
                  {!s.labelled && (
                    <span className="block text-[11px] text-slate-400">
                      no labels
                    </span>
                  )}
                </td>
                <td className="py-1 pr-2 text-right">
                  {s.anomalies.toLocaleString("en-US")}
                </td>
                <td className="py-1 pr-2 text-right">
                  {s.incidents.toLocaleString("en-US")}
                </td>
                <td className="py-1 pr-2 text-right">
                  {s.reduction?.toFixed(2) ?? "—"}
                </td>
                <td className="py-1 pr-2 text-right whitespace-nowrap">
                  {fmtRate(s.incident_precision)}
                </td>
                <td className="py-1 text-right whitespace-nowrap">
                  {fmtRate(s.positive_coverage)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {placed.length > 0 && (
        <p className="text-xs text-slate-600" data-testid="positive-incidents">
          Labelled instances:{" "}
          {placed.map(([u, i], k) => (
            <span key={u}>
              {k > 0 && " · "}
              <code className="text-[11px]">{u.slice(0, 8)}</code> →{" "}
              {i ?? "not in any incident"}
            </span>
          ))}
        </p>
      )}
      <ul className="space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
        {ev.notes.map((n) => (
          <li key={n}>• {n}</li>
        ))}
      </ul>
      <p className="text-[11px] text-slate-400">
        Correlation config {ev.correlation_config_hash} · evaluated{" "}
        {fmtTs(ev.generated_at)}
      </p>
    </div>
  );
}

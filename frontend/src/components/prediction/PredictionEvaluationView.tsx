import { useQuery } from "@tanstack/react-query";
import { Notes } from "../Notes";
import { api, ApiError } from "../../api/client";
import type { LeadTimeScore } from "../../api/types";
import { fmtDuration, fmtPct, fmtRate, fmtTs } from "../../lib/format";
import { EmptyState, ErrorState, Loading } from "../StateViews";

const AGAINST: Record<LeadTimeScore["against"], string> = {
  labels: "Against the labels",
  derived_target: "Against the derived target (no labels)",
};

export function PredictionEvaluationView({ datasetId }: { datasetId: string }) {
  const q = useQuery({
    queryKey: ["prediction-evaluation", datasetId],
    queryFn: ({ signal }) => api.predictionEvaluation(datasetId, signal),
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
  const groups = (["labels", "derived_target"] as const)
    .map((a) => [a, ev.scores.filter((s) => s.against === a)] as const)
    .filter(([, rows]) => rows.length > 0);
  return (
    <div className="space-y-4" data-testid="prediction-evaluation">
      {groups.map(([against, rows]) => (
        <div key={against} className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <caption className="mb-1 text-left font-medium text-neutral-700">
              {AGAINST[against]}
            </caption>
            <thead className="text-neutral-500">
              <tr>
                <th className="py-1 pr-2 font-medium">Segment</th>
                <th className="py-1 pr-2 font-medium">Method</th>
                <th className="py-1 pr-2 text-right font-medium">Warnings</th>
                <th className="py-1 pr-2 text-right font-medium">Precision</th>
                <th className="py-1 pr-2 text-right font-medium">Recall</th>
                <th className="py-1 pr-2 text-right font-medium">Base rate</th>
                <th className="py-1 pr-2 text-right font-medium">Lift</th>
                <th className="py-1 pr-2 text-right font-medium">
                  Warnings / day
                </th>
                <th className="py-1 text-right font-medium">
                  Lead time (median, IQR)
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => {
                const baseline = s.method.startsWith("baseline");
                return (
                  <tr
                    key={`${s.segment}-${s.method}`}
                    className={`border-t border-neutral-100 tabular-nums ${baseline ? "text-neutral-500" : ""}`}
                  >
                    <td className="py-1 pr-2">{s.segment}</td>
                    <td className="py-1 pr-2">
                      {baseline && (
                        <span className="mr-1 rounded bg-neutral-100 px-1 text-[10px] text-neutral-600">
                          baseline
                        </span>
                      )}
                      {baseline
                        ? s.method.replace(/^baseline: /, "")
                        : s.method}
                    </td>
                    <td className="py-1 pr-2 text-right">
                      {s.warnings.toLocaleString("en-US")}
                    </td>
                    <td className="py-1 pr-2 text-right whitespace-nowrap">
                      {fmtRate(s.precision)}
                    </td>
                    <td className="py-1 pr-2 text-right whitespace-nowrap">
                      {fmtRate(s.recall)}
                    </td>
                    <td className="py-1 pr-2 text-right">
                      {s.base_rate === null ? "—" : fmtPct(s.base_rate)}
                    </td>
                    <td className="py-1 pr-2 text-right">
                      {s.lift === null ? "—" : `${s.lift.toFixed(2)}×`}
                    </td>
                    <td className="py-1 pr-2 text-right">
                      {s.warnings_per_day?.toFixed(2) ?? "—"}
                    </td>
                    <td className="py-1 text-right whitespace-nowrap">
                      {fmtDuration(s.median_lead_s)}
                      {s.lead_quartiles_s.length === 3 && (
                        <span className="text-neutral-400">
                          {" "}
                          ({fmtDuration(s.lead_quartiles_s[0])}–
                          {fmtDuration(s.lead_quartiles_s[2])})
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ))}
      <p className="text-[11px] text-neutral-500">
        95% Clopper–Pearson intervals. Lift = precision ÷ base rate: 1× is no
        better than warning at random.
      </p>
      <Notes>
        {ev.notes.map((n) => (
          <li key={n}>• {n}</li>
        ))}
      </Notes>
      <p className="text-[11px] text-neutral-400">
        Prediction config {ev.prediction_config_hash} · evaluated{" "}
        {fmtTs(ev.generated_at)}
      </p>
    </div>
  );
}

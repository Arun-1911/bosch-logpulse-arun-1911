import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../../api/client";
import { fmtInt } from "../../lib/format";
import { EmptyState, ErrorState, Loading } from "../StateViews";

/** Template grouping accuracy against the LogHub 2k annotations, with the errors that remain. */
export function TemplateAccuracy({ datasetId }: { datasetId: string }) {
  const q = useQuery({
    queryKey: ["template-eval", datasetId],
    queryFn: ({ signal }) => api.templateEvaluation(datasetId, signal),
    retry: false,
  });
  if (q.isPending) return <Loading label="Loading template accuracy…" />;
  if (q.isError) {
    if (q.error instanceof ApiError && q.error.status === 404)
      return <EmptyState title="Template accuracy not evaluated">{q.error.message}</EmptyState>;
    return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  }
  const e = q.data;
  return (
    <div className="space-y-3" data-testid="template-accuracy">
      <p className="text-xs text-slate-500">
        {fmtInt(e.matched_lines)} of {fmtInt(e.annotated_lines)} annotated lines matched stored events (timestamp +
        message). Config <code>{e.config_name}</code> ({e.config_hash}).
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-slate-500">
            <tr>
              <th className="py-1 pr-3 font-medium">Annotation set</th>
              <th className="py-1 pr-3 font-medium">Mode</th>
              <th className="py-1 pr-3 text-right font-medium">GA</th>
              <th className="py-1 pr-3 text-right font-medium">FGA</th>
              <th className="py-1 text-right font-medium">Groups (ref / predicted / exact)</th>
            </tr>
          </thead>
          <tbody>
            {e.results.map((r) => (
              <tr key={`${r.variant}-${r.mode}`} className="border-t border-slate-100">
                <td className="py-1 pr-3">{r.variant}</td>
                <td className="py-1 pr-3">{r.mode === "in_situ" ? "full run, annotated lines" : "isolated 2k run"}</td>
                <td className="py-1 pr-3 text-right tabular-nums font-medium">{r.ga.toFixed(3)}</td>
                <td className="py-1 pr-3 text-right tabular-nums font-medium">{r.fga.toFixed(3)}</td>
                <td className="py-1 text-right tabular-nums text-slate-600">
                  {r.reference_groups} / {r.predicted_groups} / {r.correct_groups}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="rounded-md bg-amber-50 p-3 text-xs text-amber-900">
        <span className="font-medium">How the configuration was chosen: </span>
        {e.selection_note}
      </p>
      {e.errors.length > 0 && (
        <details className="text-xs">
          <summary className="cursor-pointer text-slate-700">
            Remaining grouping errors (corrected set, full run): {e.errors.length}
          </summary>
          <ul className="mt-2 space-y-2">
            {e.errors.map((err) => (
              <li key={`${err.kind}-${err.predicted.join()}`} className="rounded border border-slate-200 p-2">
                <span className="font-medium">{err.kind === "merged" ? "Merged" : "Split"}</span> · {err.lines} lines ·
                predicted {err.predicted.join(", ")}
                <ul className="mt-1 list-disc pl-5 font-mono text-[11px] text-slate-600">
                  {err.reference.map((r) => (
                    <li key={r} className="break-all">
                      {r}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

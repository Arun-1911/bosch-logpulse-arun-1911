import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { ErrorState, Loading } from "./StateViews";

const fmt = (n: number) => n.toLocaleString();

/** Data-quality statistics recorded by the last ingestion of one dataset. */
export function IngestionStats({ datasetId }: { datasetId: string }) {
  const q = useQuery({
    queryKey: ["ingestion", datasetId],
    queryFn: ({ signal }) => api.ingestion(datasetId, signal),
  });
  if (q.isPending) return <Loading label="Loading ingestion statistics…" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const s = q.data;
  const quality: [string, number, string][] = [
    ["Malformed lines", s.malformed, "header not recognised; raw line kept"],
    ["Continuation lines", s.continuation_lines, "folded into a multi-line record (e.g. traceback)"],
    ["Missing timestamps", s.missing_timestamp, "header parsed but time invalid"],
    ["Duplicate lines", s.duplicates, "exact repeats (kept, counted)"],
    ["Out-of-order lines", s.out_of_order, "earlier than the previous line in the same file"],
    ["Empty lines", s.empty_lines, ""],
    ["Encoding errors", s.encoding_errors, "undecodable bytes replaced"],
    ["Unknown levels", s.unknown_level, "severity token not recognised"],
  ];
  return (
    <div className="mt-4 space-y-3 border-t border-neutral-100 pt-4" data-testid={`ingestion-${datasetId}`}>
      <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <Fact label="Lines ingested" value={fmt(s.lines_read)} />
        <Fact label="Labelled units" value={fmt(s.ground_truth_units)} hint="evaluation only" />
        <Fact label="First event" value={s.first_ts?.replace("T", " ").slice(0, 19) ?? "—"} />
        <Fact label="Last event" value={s.last_ts?.replace("T", " ").slice(0, 19) ?? "—"} />
      </div>
      <table className="w-full text-left text-xs">
        <caption className="sr-only">Data quality counts</caption>
        <tbody>
          {quality.map(([label, value, hint]) => (
            <tr key={label} className="border-b border-neutral-50">
              <th scope="row" className="py-1 pr-2 font-normal text-neutral-600">
                {label}
              </th>
              <td className={`py-1 pr-2 text-right tabular-nums ${value > 0 ? "font-medium text-amber-700" : "text-neutral-500"}`}>
                {fmt(value)}
              </td>
              <td className="hidden py-1 text-neutral-400 sm:table-cell">{hint}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="break-words text-xs text-neutral-500">
        Files:{" "}
        {Object.entries(s.files)
          .map(([f, n]) => `${f} (${fmt(n)})`)
          .join(", ")}{" "}
        · parsed in {s.duration_s.toFixed(1)} s
      </p>
    </div>
  );
}

function Fact({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div>
      <p className="text-xs text-neutral-500">
        {label}
        {hint && <span className="text-neutral-400"> ({hint})</span>}
      </p>
      <p className="font-semibold tabular-nums text-ink">{value}</p>
    </div>
  );
}

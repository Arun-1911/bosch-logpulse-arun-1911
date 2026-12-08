import type { Distribution } from "../../api/types";
import { fmtInt, fmtPct, LEVEL_COLORS } from "../../lib/format";

const LABELS: Record<string, string> = {
  level: "Level",
  service: "Service",
  component: "Component",
  host: "Host / node",
  source_file: "Source file",
};

/** Horizontal bars as plain HTML: values stay readable text, colour is never the only cue. */
export function BarList({ dist, total, colorByValue = false }: { dist: Distribution; total: number; colorByValue?: boolean }) {
  const max = Math.max(1, ...dist.items.map((i) => i.count));
  const shown = dist.items.reduce((s, i) => s + i.count, 0);
  const rest = total - shown - dist.null_count;
  return (
    <figure className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm" data-testid={`dist-${dist.dimension}`}>
      <figcaption className="mb-2 flex items-baseline justify-between gap-2">
        <span className="text-sm font-semibold text-slate-800">{LABELS[dist.dimension] ?? dist.dimension}</span>
        <span className="text-xs text-slate-500">{fmtInt(dist.distinct)} distinct</span>
      </figcaption>
      <table className="w-full text-xs">
        <tbody>
          {dist.items.map((item) => (
            <tr key={item.value ?? "null"} title={`${item.value}: ${fmtInt(item.count)} (${fmtPct(item.count / total, 2)})`}>
              <th scope="row" className="max-w-40 truncate py-0.5 pr-2 text-left font-normal text-slate-700">
                {item.value}
              </th>
              <td className="w-1/2 py-0.5">
                <div
                  className="h-2.5 rounded-r"
                  style={{
                    width: `${Math.max(1, (item.count / max) * 100)}%`,
                    background: colorByValue ? (LEVEL_COLORS[item.value ?? ""] ?? "#94a3b8") : "#257de0",
                  }}
                />
              </td>
              <td className="py-0.5 pl-2 text-right tabular-nums text-slate-600">{fmtInt(item.count)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {(rest > 0 || dist.null_count > 0) && (
        <p className="mt-2 text-xs text-slate-500">
          {rest > 0 && <>Other values: {fmtInt(rest)}. </>}
          {dist.null_count > 0 && <>Not present: {fmtInt(dist.null_count)}.</>}
        </p>
      )}
    </figure>
  );
}

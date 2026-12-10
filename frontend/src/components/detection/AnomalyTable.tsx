import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import type { AnomalyQuery, DetectorSummary, Severity } from "../../api/types";
import { fmtDetector, fmtTs, SEVERITY_STYLES } from "../../lib/format";
import { ErrorState, Loading } from "../StateViews";
import { AnomalyDetailPanel } from "./AnomalyDetailPanel";

const PAGE = 25;
const SEVERITIES: Severity[] = ["critical", "high", "medium", "low"];

export function SeverityBadge({ severity }: { severity: string }) {
  return (
    <span
      className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-medium capitalize ring-1 ${SEVERITY_STYLES[severity] ?? ""}`}
    >
      {severity}
    </span>
  );
}

export function AnomalyTable({
  datasetId,
  detectors,
  detector,
  onDetector,
}: {
  datasetId: string;
  detectors: DetectorSummary[];
  detector: string;
  onDetector: (d: string) => void;
}) {
  const [severity, setSeverity] = useState<Severity | "">("");
  const [baselines, setBaselines] = useState(false);
  const [sort, setSort] = useState<"time" | "score">("time");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const isBaseline =
    detectors.find((d) => d.detector === detector)?.is_baseline ?? false;
  const params: AnomalyQuery = {
    detector: detector || undefined,
    severity: severity || undefined,
    include_baselines: baselines || isBaseline,
    sort,
    limit: PAGE,
    offset,
  };
  const q = useQuery({
    queryKey: ["anomalies", datasetId, params],
    queryFn: ({ signal }) => api.anomalies(datasetId, params, signal),
    placeholderData: (prev) => prev,
  });
  const reset = () => {
    setOffset(0);
    setSelected(null);
  };
  const select =
    "rounded-md border border-neutral-300 bg-white px-2 py-1 text-sm";

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-1.5">
          <span className="text-neutral-500">Detector</span>
          <select
            aria-label="Detector"
            className={select}
            value={detector}
            onChange={(e) => {
              onDetector(e.target.value);
              reset();
            }}
          >
            <option value="">All</option>
            {detectors.map((d) => (
              <option key={d.detector} value={d.detector}>
                {fmtDetector(d.detector)}
                {d.is_baseline ? " (baseline)" : ""}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1.5">
          <span className="text-neutral-500">Severity</span>
          <select
            aria-label="Severity"
            className={select}
            value={severity}
            onChange={(e) => {
              setSeverity(e.target.value as Severity | "");
              reset();
            }}
          >
            <option value="">All</option>
            {SEVERITIES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1.5">
          <span className="text-neutral-500">Sort</span>
          <select
            aria-label="Sort"
            className={select}
            value={sort}
            onChange={(e) => {
              setSort(e.target.value as "time" | "score");
              reset();
            }}
          >
            <option value="time">Time</option>
            <option value="score">Score</option>
          </select>
        </label>
        <label className="flex items-center gap-1.5 text-neutral-600">
          <input
            type="checkbox"
            checked={baselines || isBaseline}
            disabled={isBaseline}
            onChange={(e) => {
              setBaselines(e.target.checked);
              reset();
            }}
          />
          Include baseline detectors
        </label>
      </div>
      {q.isPending && <Loading label="Loading anomalies…" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data && q.data.total === 0 && (
        <p className="p-4 text-sm text-neutral-500">
          No anomalies match these filters.
        </p>
      )}
      {q.data && q.data.total > 0 && (
        <>
          <div className="overflow-x-auto">
            <table
              className="w-full text-left text-xs"
              data-testid="anomaly-table"
            >
              <thead className="text-neutral-500">
                <tr>
                  <th className="py-1 pr-2 font-medium">Detected at</th>
                  <th className="py-1 pr-2 font-medium">Severity</th>
                  <th className="py-1 pr-2 font-medium">Detector</th>
                  <th className="py-1 pr-2 font-medium">Finding</th>
                  <th
                    className="py-1 text-right font-medium"
                    title="Detector score; not a probability"
                  >
                    Score / threshold
                  </th>
                </tr>
              </thead>
              <tbody>
                {q.data.items.map((a) => (
                  <tr
                    key={a.anomaly_id}
                    onClick={() =>
                      setSelected(
                        a.anomaly_id === selected ? null : a.anomaly_id,
                      )
                    }
                    className={`cursor-pointer border-t border-neutral-100 align-top hover:bg-neutral-50 ${a.anomaly_id === selected ? "bg-neutral-100/70 shadow-[inset_2px_0_0_var(--color-brand-600)]" : ""}`}
                  >
                    <td className="py-1.5 pr-2 whitespace-nowrap tabular-nums">
                      {fmtTs(a.detected_at ?? a.start_ts)}
                    </td>
                    <td className="py-1.5 pr-2">
                      <SeverityBadge severity={a.severity} />
                    </td>
                    <td className="py-1.5 pr-2 whitespace-nowrap">
                      {fmtDetector(a.detector)}
                    </td>
                    <td className="py-1.5 pr-2">
                      <button
                        type="button"
                        className="text-left font-medium text-neutral-800 hover:underline"
                      >
                        {a.title}
                      </button>
                      <span className="block text-neutral-500">{a.summary}</span>
                    </td>
                    <td className="py-1.5 text-right whitespace-nowrap tabular-nums">
                      {a.score.toFixed(1)} / {a.threshold.toFixed(1)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between text-xs text-neutral-500">
            <span>
              {offset + 1}–{Math.min(offset + PAGE, q.data.total)} of{" "}
              {q.data.total.toLocaleString("en-US")}
            </span>
            <span className="space-x-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(offset - PAGE)}
                className="rounded-full border border-line px-3 py-1 font-medium text-ink transition-colors hover:border-ink disabled:border-transparent disabled:text-neutral-300"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={offset + PAGE >= q.data.total}
                onClick={() => setOffset(offset + PAGE)}
                className="rounded-full border border-line px-3 py-1 font-medium text-ink transition-colors hover:border-ink disabled:border-transparent disabled:text-neutral-300"
              >
                Next
              </button>
            </span>
          </div>
        </>
      )}
      {selected && (
        <AnomalyDetailPanel
          datasetId={datasetId}
          anomalyId={selected}
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  );
}

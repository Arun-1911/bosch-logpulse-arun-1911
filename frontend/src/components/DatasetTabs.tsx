import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { api } from "../api/client";
import type { DatasetInfo } from "../api/types";

/** The ingested datasets and the one selected by `?ds=` (falls back to the first ingested). */
export function useIngestedDataset() {
  const [params, setParams] = useSearchParams();
  const datasets = useQuery({
    queryKey: ["datasets"],
    queryFn: ({ signal }) => api.datasets(signal),
  });
  const ingested = datasets.data?.filter((d) => d.ingested) ?? [];
  const requested = params.get("ds");
  const current =
    ingested.find((d) => d.dataset_id === requested)?.dataset_id ??
    ingested[0]?.dataset_id;
  return {
    datasets,
    ingested,
    current,
    select: (id: string) => setParams({ ds: id }),
  };
}

export function DatasetTabs({
  ingested,
  current,
  onSelect,
}: {
  ingested: DatasetInfo[];
  current: string | undefined;
  onSelect: (id: string) => void;
}) {
  if (ingested.length === 0) return null;
  return (
    <div
      role="tablist"
      aria-label="Dataset"
      className="inline-flex gap-0.5 rounded-full border border-line bg-white p-1"
    >
      {ingested.map((d) => (
        <button
          key={d.dataset_id}
          type="button"
          role="tab"
          aria-selected={d.dataset_id === current}
          onClick={() => onSelect(d.dataset_id)}
          className={`rounded-full px-3.5 py-1.5 text-[13px] whitespace-nowrap transition-colors ${d.dataset_id === current ? "bg-ink font-medium text-white" : "text-neutral-500 hover:text-ink"}`}
        >
          {d.name}
        </button>
      ))}
    </div>
  );
}

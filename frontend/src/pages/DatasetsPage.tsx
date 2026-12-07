import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { IngestionStats } from "../components/IngestionStats";
import { EmptyState, ErrorState, Loading } from "../components/StateViews";

export function DatasetsPage() {
  const q = useQuery({ queryKey: ["datasets"], queryFn: ({ signal }) => api.datasets(signal) });

  return (
    <section className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-slate-900">Datasets</h1>
        <p className="text-sm text-slate-500">Official LogHub datasets supported by this installation.</p>
      </header>
      {q.isPending && <Loading label="Loading datasets…" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data && q.data.length === 0 && <EmptyState title="No datasets registered" />}
      {q.data && q.data.length > 0 && (
        <ul className="grid gap-4 lg:grid-cols-2">
          {q.data.map((d) => (
            <li key={d.dataset_id} className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <h2 className="font-semibold text-slate-900">{d.name}</h2>
                <div className="flex flex-wrap gap-2">
                  <Badge ok={d.raw_available} yes="raw files present" no="raw files missing" />
                  <Badge ok={d.ingested} yes="ingested" no="not ingested" />
                </div>
              </div>
              <p className="mt-1 text-sm text-slate-600">{d.domain}</p>
              <p className="mt-3 text-sm text-slate-700">{d.description}</p>
              <p className="mt-3 text-xs text-slate-500">
                <span className="font-medium">Labels: </span>
                {d.label_semantics}
              </p>
              {d.ingested ? (
                <IngestionStats datasetId={d.dataset_id} />
              ) : (
                <p className="mt-3 text-xs text-slate-500">
                  Not ingested yet. Run <code>logpulse ingest {d.dataset_id}</code>.
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Badge({ ok, yes, no }: { ok: boolean; yes: string; no: string }) {
  return (
    <span
      className={`whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${
        ok ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-600"
      }`}
    >
      {ok ? yes : no}
    </span>
  );
}

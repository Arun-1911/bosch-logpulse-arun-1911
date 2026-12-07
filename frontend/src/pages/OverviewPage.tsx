import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { ErrorState, Loading } from "../components/StateViews";

export function OverviewPage() {
  const health = useQuery({ queryKey: ["health"], queryFn: ({ signal }) => api.health(signal) });

  return (
    <section className="space-y-6">
      <header>
        <h1 className="text-2xl font-semibold text-slate-900">System overview</h1>
        <p className="text-sm text-slate-500">Status of the LogPulse backend and analysis store.</p>
      </header>
      {health.isPending && <Loading label="Checking backend…" />}
      {health.isError && <ErrorState error={health.error} onRetry={() => health.refetch()} />}
      {health.data && (
        <dl className="grid gap-4 sm:grid-cols-3">
          <Stat label="API status" value={health.data.status} tone={health.data.status === "ok" ? "good" : "warn"} />
          <Stat label="Database" value={health.data.database} tone={health.data.database === "ready" ? "good" : "warn"} />
          <Stat label="API version" value={health.data.version} />
          {health.data.detail && <p className="text-sm text-amber-700 sm:col-span-3">{health.data.detail}</p>}
        </dl>
      )}
    </section>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: "good" | "warn" }) {
  const color = tone === "good" ? "text-emerald-700" : tone === "warn" ? "text-amber-700" : "text-slate-900";
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <dt className="text-xs uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className={`mt-1 text-lg font-semibold ${color}`}>{value}</dd>
    </div>
  );
}

import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api, ApiError } from "../api/client";
import { DatasetTabs, useIngestedDataset } from "../components/DatasetTabs";
import { Panel } from "../components/Panel";
import { PriorityBadge, RecommendationItem } from "../components/rca/RcaParts";
import { EmptyState, ErrorState, Loading } from "../components/StateViews";

export function RecommendationsPage() {
  const { datasets, ingested, current, select } = useIngestedDataset();
  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">
            Recommendations
          </h1>
          <p className="text-sm text-slate-500">
            Preventive and corrective actions, grouped by the playbook rule that
            produced them. Each one acts on a supported root-cause hypothesis
            and cites its evidence.
          </p>
        </div>
        <DatasetTabs ingested={ingested} current={current} onSelect={select} />
      </header>
      {datasets.isPending && <Loading label="Loading datasets…" />}
      {datasets.isError && (
        <ErrorState error={datasets.error} onRetry={() => datasets.refetch()} />
      )}
      {datasets.data && ingested.length === 0 && (
        <EmptyState title="No dataset ingested yet" />
      )}
      {current && <DatasetRecommendations key={current} datasetId={current} />}
    </section>
  );
}

function DatasetRecommendations({ datasetId }: { datasetId: string }) {
  const q = useQuery({
    queryKey: ["recommendations", datasetId],
    queryFn: ({ signal }) => api.recommendations(datasetId, signal),
    retry: false,
  });
  if (q.isPending) return <Loading label="Loading recommendations…" />;
  if (q.isError) {
    if (q.error instanceof ApiError && q.error.status === 404)
      return (
        <EmptyState title="No recommendations yet">
          {q.error.message}
        </EmptyState>
      );
    return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  }
  if (q.data.length === 0)
    return (
      <EmptyState title="No recommendations">
        No incident has a supported hypothesis that a rule acts on.
      </EmptyState>
    );
  return (
    <div className="space-y-4" data-testid={`recommendations-${datasetId}`}>
      <p className="text-xs text-slate-500">
        The wording comes from a declared playbook written for LogPulse (matched
        by hypothesis kind and keywords in the template text); the facts and
        evidence come from the analysis. Each card shows the highest-priority
        instance in full.
      </p>
      {q.data.map((s) => (
        <Panel
          key={s.playbook_id}
          title={s.title}
          subtitle={
            <span className="flex flex-wrap items-center gap-2">
              <PriorityBadge priority={s.priority} />
              <span className="capitalize">{s.kind}</span>
              <span>
                · {s.incidents} incident{s.incidents === 1 ? "" : "s"} · rule{" "}
                {s.playbook_id}
              </span>
            </span>
          }
        >
          <ul className="space-y-2">
            <RecommendationItem r={s.example} />
          </ul>
          <p
            className="mt-2 text-xs text-slate-600"
            data-testid="rec-incidents"
          >
            Incidents:{" "}
            {s.incident_ids.map((id, i) => (
              <span key={id}>
                {i > 0 && ", "}
                <Link
                  className="text-sky-700 hover:underline"
                  to={`/root-cause?ds=${datasetId}&incident=${id}`}
                >
                  {id}
                </Link>
              </span>
            ))}
            {s.incidents > s.incident_ids.length &&
              ` and ${s.incidents - s.incident_ids.length} more`}
          </p>
        </Panel>
      ))}
    </div>
  );
}

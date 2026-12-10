import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { IncidentRiskTier, Tier } from "../../api/types";
import { fmtDetector, fmtTs } from "../../lib/format";
import { SeverityBadge } from "../detection/AnomalyTable";
import { ErrorState, Loading } from "../StateViews";
import { EvidenceGraphView, fmtBasis } from "./EvidenceGraphView";
import { IncidentTimelineView } from "./IncidentTimelineView";

export function IncidentDetailPanel({
  datasetId,
  incidentId,
}: {
  datasetId: string;
  incidentId: string;
}) {
  const q = useQuery({
    queryKey: ["incident", datasetId, incidentId],
    queryFn: ({ signal }) => api.incident(datasetId, incidentId, signal),
  });
  // BGL rack incidents only; a 404 (no tiers for this dataset) simply hides the block
  const tiers = useQuery({
    queryKey: ["risk-tiers", datasetId],
    queryFn: ({ signal }) => api.riskTiers(datasetId, signal),
    retry: false,
  });
  if (q.isPending) return <Loading label="Loading incident…" />;
  if (q.isError)
    return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const { incident: inc, anomalies, graph } = q.data;
  const title = new Map(anomalies.map((a) => [a.anomaly_id, a.title]));
  const tier = tiers.data?.tiers.find((t) => t.incident_id === inc.incident_id);
  return (
    <section
      className="space-y-4"
      data-testid="incident-detail"
      aria-label="Incident detail"
    >
      <div>
        <p className="text-xs text-neutral-500">{inc.incident_id}</p>
        <h3 className="font-semibold text-ink">
          {inc.title} <SeverityBadge severity={inc.severity} />
        </h3>
        <p className="text-sm text-neutral-600">{inc.summary}</p>
        <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5 text-xs">
          <dt className="text-neutral-500">Span</dt>
          <dd className="tabular-nums">
            {fmtTs(inc.start_ts)} → {fmtTs(inc.end_ts)}
          </dd>
          <dt className="text-neutral-500">First alert</dt>
          <dd className="tabular-nums">{fmtTs(inc.detected_at)}</dd>
          <dt className="text-neutral-500">Correlated by</dt>
          <dd>
            {inc.correlation_basis.length
              ? fmtBasis(inc.correlation_basis)
              : "nothing (single anomaly)"}
          </dd>
          {inc.services.length > 0 && (
            <>
              <dt className="text-neutral-500">Services</dt>
              <dd>{inc.services.join(", ")}</dd>
            </>
          )}
        </dl>
      </div>
      {tier && <TierBlock tier={tier} />}
      <IncidentTimelineView
        datasetId={datasetId}
        incidentId={inc.incident_id}
      />
      <div>
        <h4 className="text-xs font-medium text-neutral-700">
          Member anomalies ({anomalies.length})
        </h4>
        <ul className="mt-1 space-y-1 text-xs">
          {anomalies.map((a) => (
            <li
              key={a.anomaly_id}
              className="flex flex-wrap items-baseline gap-2"
            >
              <SeverityBadge severity={a.severity} />
              <span className="tabular-nums text-neutral-500">
                {fmtTs(a.detected_at ?? a.start_ts)}
              </span>
              <span className="text-neutral-500">{fmtDetector(a.detector)}</span>
              <span className="text-neutral-800">{a.title}</span>
            </li>
          ))}
        </ul>
      </div>
      {inc.links.length > 0 && (
        <div className="overflow-x-auto">
          <h4 className="text-xs font-medium text-neutral-700">
            Why these were grouped
          </h4>
          <table
            className="mt-1 w-full text-left text-xs"
            data-testid="incident-links"
          >
            <tbody>
              {inc.links.map((l) => (
                <tr
                  key={`${l.source}|${l.target}`}
                  className="border-t border-neutral-100 align-top"
                >
                  <td className="py-1 pr-2">
                    {title.get(l.source) ?? l.source}
                  </td>
                  <td className="py-1 pr-2 whitespace-nowrap font-medium text-neutral-700">
                    {fmtBasis(l.basis)}
                  </td>
                  <td className="py-1 pr-2">
                    {title.get(l.target) ?? l.target}
                  </td>
                  <td className="py-1 text-neutral-400">{l.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div>
        <h4 className="mb-1 text-xs font-medium text-neutral-700">
          Evidence graph
        </h4>
        <EvidenceGraphView graph={graph} />
      </div>
    </section>
  );
}

const TIER_TONE: Record<Tier, string> = {
  High: "bg-red-100 text-red-800",
  Med: "bg-amber-100 text-amber-800",
  Low: "bg-neutral-100 text-neutral-700",
};

function TierBlock({ tier }: { tier: IncidentRiskTier }) {
  return (
    <div
      className="rounded border border-neutral-200 p-3 text-xs"
      data-testid="risk-tier"
    >
      <h4 className="font-medium text-neutral-700">
        Risk tier{" "}
        <span className={`rounded px-1.5 py-0.5 ${TIER_TONE[tier.tier]}`}>
          {tier.tier}
        </span>
        {tier.tier_now !== tier.tier && (
          <span className="ml-1 text-neutral-500">
            → {tier.tier_now} at {fmtTs(tier.upgraded_at)}
          </span>
        )}
      </h4>
      <p className="mt-1 text-neutral-500">
        Decided at {fmtTs(tier.decided_at)} from the first 5 minutes; a table
        lookup, not a probability. Owner: {tier.owner}.
      </p>
      <ul className="mt-1 list-disc pl-4 text-neutral-700">
        {tier.reasons.map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ul>
    </div>
  );
}

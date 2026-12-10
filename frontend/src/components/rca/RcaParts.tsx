import type {
  EvidenceRef,
  Hypothesis,
  HypothesisKind,
  Priority,
  Recommendation,
  Support,
} from "../../api/types";
import { SEVERITY_STYLES, fmtTs } from "../../lib/format";

export const KIND_LABEL: Record<HypothesisKind, string> = {
  collection_gap: "Collection gap",
  phase_delay: "Phase delay",
  unusual_template: "Unusual template",
  new_template: "New template",
  contention: "Concurrent builds",
  sequence_deviation: "Unseen path",
  first_failure: "First failure",
};

/** Support is graded evidence strength, shown with its word (never colour alone). */
const SUPPORT_STYLE: Record<Support, string> = {
  strong: "bg-neutral-800 text-white ring-neutral-800",
  moderate: "bg-neutral-200 text-neutral-800 ring-neutral-300",
  weak: "bg-white text-neutral-600 ring-neutral-300",
  not_supported: "bg-white text-neutral-400 ring-neutral-200",
};

const PRIORITY_STYLE: Record<Priority, string> = {
  high: SEVERITY_STYLES.critical,
  medium: SEVERITY_STYLES.medium,
  low: SEVERITY_STYLES.low,
};

export function SupportBadge({ support }: { support: Support }) {
  return (
    <span
      className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-medium ring-1 ${SUPPORT_STYLE[support]}`}
    >
      {support === "not_supported" ? "not supported" : `${support} support`}
    </span>
  );
}

export function PriorityBadge({ priority }: { priority: Priority }) {
  return (
    <span
      className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-medium ring-1 ${PRIORITY_STYLE[priority]}`}
    >
      {priority} priority
    </span>
  );
}

export function fmtP(p: number | null): string {
  if (p === null) return "—";
  if (p <= 1e-300) return "p < 1e-300";
  if (p < 0.001) return `p ≈ ${p.toExponential(1)}`;
  return `p ≈ ${p.toFixed(3)}`;
}

function EvidenceList({ items }: { items: EvidenceRef[] }) {
  return (
    <details className="mt-1 text-[11px] text-neutral-600">
      <summary className="cursor-pointer font-medium text-ink hover:text-brand-700">
        Evidence ({items.length})
      </summary>
      <ul className="mt-1 space-y-0.5">
        {items.map((e, i) => (
          <li key={`${e.kind}-${e.ref}-${i}`} className="break-all">
            <span className="text-neutral-400">
              {e.kind === "event" ? `line #${e.ref}` : `${e.kind} ${e.ref}`}
            </span>{" "}
            {e.note}
          </li>
        ))}
      </ul>
    </details>
  );
}

export function HypothesisItem({ h }: { h: Hypothesis }) {
  return (
    <li
      className="rounded border border-neutral-200 p-2 text-xs"
      data-testid="hypothesis"
    >
      <div className="flex flex-wrap items-center gap-2">
        {h.rank !== null && (
          <span className="font-semibold tabular-nums text-ink">
            #{h.rank}
          </span>
        )}
        <span className="font-medium text-neutral-700">{KIND_LABEL[h.kind]}</span>
        <SupportBadge support={h.support} />
        {h.earliest && (
          <span className="text-[11px] text-neutral-500">
            earliest unusual signal
          </span>
        )}
      </div>
      <p className="mt-1 text-neutral-800">{h.statement}</p>
      {h.detail && h.detail !== h.statement && (
        <p className="mt-0.5 break-all text-[11px] text-neutral-500">
          {h.detail}
        </p>
      )}
      <p className="mt-0.5 text-[11px] text-neutral-500 tabular-nums">
        {[
          h.p_value !== null ? fmtP(h.p_value) : null,
          h.weight !== null
            ? `${Math.round(h.weight * 100)}% of the ranking score`
            : null,
          h.component,
          h.location ? `on ${h.location}` : null,
          h.first_seen ? `from ${fmtTs(h.first_seen)}` : null,
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      {h.caveat && (
        <p className="mt-0.5 text-[11px] text-amber-800">{h.caveat}</p>
      )}
      <EvidenceList items={h.evidence} />
    </li>
  );
}

export function RecommendationItem({
  r,
  rankOf,
}: {
  r: Recommendation;
  rankOf?: (hypothesisId: string | null) => number | null;
}) {
  const rank = rankOf?.(r.hypothesis_id) ?? null;
  return (
    <li
      className="rounded border border-neutral-200 p-2 text-xs"
      data-testid="recommendation"
    >
      <div className="flex flex-wrap items-center gap-2">
        <PriorityBadge priority={r.priority} />
        <span className="text-[11px] capitalize text-neutral-500">{r.kind}</span>
        <span className="font-medium text-ink">{r.title}</span>
      </div>
      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-neutral-700">
        {r.actions.map((a) => (
          <li key={a}>{a}</li>
        ))}
      </ul>
      <p className="mt-1 text-[11px] text-neutral-500">
        {r.rationale}{" "}
        {rank !== null ? `Acts on hypothesis #${rank}.` : r.matched_on}{" "}
        <span className="text-neutral-400">Rule {r.playbook_id}.</span>
      </p>
      <EvidenceList items={r.triggered_by} />
    </li>
  );
}

import { InfoTip } from "./InfoTip";

/** Run facts as one quiet strip (label, value, detail behind an info tip) instead of a grid of boxes. */
export function MetaStrip({ facts }: { facts: [string, string, string?][] }) {
  return (
    <dl className="flex flex-wrap gap-x-8 gap-y-3 rounded-2xl border border-line bg-white px-5 py-3.5">
      {facts.map(([label, value, hint]) => (
        <div key={label} className="min-w-0">
          <dt className="eyebrow flex items-center gap-1.5">
            {label}
            {hint && <InfoTip label={`About ${label}`}>{hint}</InfoTip>}
          </dt>
          <dd className="mt-1 truncate font-mono text-[13px] text-ink">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

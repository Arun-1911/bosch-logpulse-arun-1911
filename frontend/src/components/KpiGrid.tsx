/** Headline figures as one joined strip of tiles: label, large value, one muted line of context. */
export function KpiGrid({ facts }: { facts: [string, string, string?][] }) {
  const cols = facts.length >= 7 ? "xl:grid-cols-7 sm:grid-cols-4" : facts.length === 5 ? "lg:grid-cols-5" : "lg:grid-cols-4";
  return (
    <dl className={`grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-line bg-line ${cols}`}>
      {facts.map(([label, value, hint]) => (
        <div key={label} className="min-w-0 bg-white px-4 py-4">
          <dt className="eyebrow truncate">{label}</dt>
          <dd
            className={`mt-2 truncate font-display font-semibold tracking-[-0.02em] text-ink ${value.length > 12 ? "text-[15px] leading-7" : "text-xl"}`}
            title={value}
          >
            {value}
          </dd>
          {hint && <dd className="mt-1 text-[11px] leading-snug text-neutral-400">{hint}</dd>}
        </div>
      ))}
    </dl>
  );
}

/** The LogPulse mark: a red tile with a heartbeat trace that sweeps through it. */
export function PulseMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden className="shrink-0">
      <rect width="32" height="32" rx="8" fill="var(--color-brand-600)" />
      <path
        d="M4 17h6l2.5-6 4 12 3-9 1.8 3H28"
        fill="none"
        stroke="#fff"
        strokeOpacity="0.35"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M4 17h6l2.5-6 4 12 3-9 1.8 3H28"
        fill="none"
        stroke="#fff"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeDasharray="22 42"
        className="animate-pulse-trace"
      />
    </svg>
  );
}

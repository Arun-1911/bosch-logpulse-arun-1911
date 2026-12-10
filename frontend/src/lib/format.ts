export const fmtInt = (n: number) => n.toLocaleString("en-US");

export function fmtPct(x: number, digits = 1): string {
  if (x > 0 && x < 10 ** -(digits + 2)) return `<${(10 ** -digits).toFixed(digits)}%`;
  return `${(x * 100).toFixed(digits)}%`;
}

/** Timestamps are shown exactly as written in the logs (no timezone conversion). */
export const fmtTs = (ts: string | null | undefined) => (ts ? ts.replace("T", " ").slice(0, 19) : "—");

export function fmtDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 1) return `${(seconds * 1000).toFixed(0)} ms`;
  if (seconds < 120) return `${seconds.toFixed(1)} s`;
  if (seconds < 7200) return `${(seconds / 60).toFixed(1)} min`;
  if (seconds < 172800) return `${(seconds / 3600).toFixed(1)} h`;
  return `${(seconds / 86400).toFixed(1)} d`;
}

/**
 * Level colours on the red/white theme: a red ramp for problem levels (darkest = most severe), amber for
 * warnings, greys for the rest. Every chart that uses them also names the level in text.
 */
export const LEVEL_COLORS: Record<string, string> = {
  CRITICAL: "#8f0010",
  ERROR: "#e20015",
  WARNING: "#e8a10c",
  INFO: "#52525b",
  DEBUG: "#a1a1aa",
  UNKNOWN: "#a1a1aa",
  NONE: "#d4d4d8",
};

/** Chart chrome shared by every ECharts view. */
export const CHART = {
  ink: "#0c0c0d",
  text: "#3f3f46",
  muted: "#a1a1aa",
  axis: "#e4e4e7",
  grid: "#f4f4f5",
  brand: "#e20015",
  font: 'Inter, "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif',
};

export const chartTooltip = {
  backgroundColor: "#0c0c0d",
  borderWidth: 0,
  padding: [8, 12],
  textStyle: { color: "#f4f4f5", fontSize: 12, fontFamily: CHART.font },
  extraCssText: "border-radius:10px;box-shadow:0 12px 32px -8px rgba(0,0,0,.35);",
};

export const LEVEL_ORDER = ["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG", "UNKNOWN", "NONE"];

export function sortLevels(levels: string[]): string[] {
  const rank = (l: string) => (LEVEL_ORDER.includes(l) ? LEVEL_ORDER.indexOf(l) : LEVEL_ORDER.length);
  return [...levels].sort((a, b) => rank(a) - rank(b));
}

/** Anomaly severity: the reserved status palette, always shown with its label (never colour alone). */
export const SEVERITY_STYLES: Record<string, string> = {
  critical: "bg-red-50 text-red-800 ring-red-200",
  high: "bg-orange-50 text-orange-800 ring-orange-200",
  medium: "bg-amber-50 text-amber-800 ring-amber-200",
  low: "bg-neutral-50 text-neutral-700 ring-neutral-200",
};

/** "k/n = 0.80 [0.28–0.99]" for a rate with its 95% interval. */
export function fmtRate(r: { k: number; n: number; value: number | null; ci95: { low: number; high: number } | null } | null): string {
  if (!r || r.value === null) return "—";
  const ci = r.ci95 ? ` [${r.ci95.low.toFixed(2)}–${r.ci95.high.toFixed(2)}]` : "";
  return `${r.k}/${r.n} = ${r.value.toFixed(2)}${ci}`;
}

/** Detector ids as words, e.g. lifecycle_phase_timing -> "lifecycle phase timing". */
export const fmtDetector = (d: string) => d.replaceAll("_", " ");

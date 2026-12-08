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

/** Severity colours: status palette for problem levels, neutral blue for INFO, gray otherwise. */
export const LEVEL_COLORS: Record<string, string> = {
  CRITICAL: "#dc3c3d",
  ERROR: "#f18a59",
  WARNING: "#fbb315",
  INFO: "#257de0",
  DEBUG: "#94a3b8",
  UNKNOWN: "#94a3b8",
  NONE: "#cbd5e1",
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
  low: "bg-slate-50 text-slate-700 ring-slate-200",
};

/** "k/n = 0.80 [0.28–0.99]" for a rate with its 95% interval. */
export function fmtRate(r: { k: number; n: number; value: number | null; ci95: { low: number; high: number } | null } | null): string {
  if (!r || r.value === null) return "—";
  const ci = r.ci95 ? ` [${r.ci95.low.toFixed(2)}–${r.ci95.high.toFixed(2)}]` : "";
  return `${r.k}/${r.n} = ${r.value.toFixed(2)}${ci}`;
}

/** Detector ids as words, e.g. lifecycle_phase_timing -> "lifecycle phase timing". */
export const fmtDetector = (d: string) => d.replaceAll("_", " ");

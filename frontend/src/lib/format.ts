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

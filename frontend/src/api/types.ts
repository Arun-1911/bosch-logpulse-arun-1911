// Mirrors backend Pydantic models (backend/logpulse/domain/models.py, api/routes/*.py).

export interface Health {
  status: "ok" | "degraded";
  version: string;
  database: "ready" | "missing" | "error";
  schema_version: number | null;
  detail: string | null;
}

export interface DatasetInfo {
  dataset_id: string;
  name: string;
  domain: string;
  description: string;
  label_semantics: string;
  raw_available: boolean;
  ingested: boolean;
  event_count: number | null;
}

export interface IngestStats {
  dataset_id: string;
  files: Record<string, number>;
  lines_read: number;
  events_parsed: number;
  malformed: number;
  continuation_lines: number;
  missing_timestamp: number;
  empty_lines: number;
  encoding_errors: number;
  unknown_level: number;
  duplicates: number;
  out_of_order: number;
  first_ts: string | null;
  last_ts: string | null;
  ground_truth_units: number;
  duration_s: number;
}

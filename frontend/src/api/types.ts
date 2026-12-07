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

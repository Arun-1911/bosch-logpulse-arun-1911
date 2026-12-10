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

// --- Phase 3b: templates and exploratory analytics ---

export interface EvidenceRef {
  kind: "event" | "template" | "metric" | "session" | "anomaly" | "incident" | "precursor";
  ref: string;
  note: string;
}

export interface TemplateInfo {
  template_id: string;
  template: string;
  event_count: number;
  share: number;
  first_seen_seq: number;
  first_ts: string | null;
  last_ts: string | null;
  levels: Record<string, number>;
}

export interface TemplatePage {
  total: number;
  items: TemplateInfo[];
}

export interface EventSample {
  event_seq: number;
  ts: string | null;
  level: string | null;
  component: string | null;
  source_file: string;
  line_no: number;
  message: string | null;
}

export interface TemplateDetail {
  template: TemplateInfo;
  samples: EventSample[];
  evidence: EvidenceRef[];
}

export interface TemplateMiningRun {
  dataset_id: string;
  config_name: string;
  config_hash: string;
  config: Record<string, unknown>;
  events_mined: number;
  events_skipped: number;
  template_count: number;
  duration_s: number;
  method: string;
}

export interface CountItem {
  value: string | null;
  count: number;
}

export interface Distribution {
  dimension: string;
  distinct: number;
  null_count: number;
  items: CountItem[];
}

export interface NumericSummary {
  count: number;
  p50: number | null;
  p90: number | null;
  p99: number | null;
  max: number | null;
}

export interface SessionSummary {
  key: string;
  sessions: number;
  events_per_session: NumericSummary;
  duration_s: NumericSummary;
  multi_file: number;
}

export interface TimeGap {
  before_seq: number;
  after_seq: number;
  start_ts: string;
  end_ts: string;
  seconds: number;
}

export interface DatasetOverview {
  dataset_id: string;
  generated_at: string;
  events: number;
  first_ts: string | null;
  last_ts: string | null;
  span_s: number;
  bin_seconds: number;
  active_bins: number;
  total_bins: number;
  error_share: number;
  levels: Distribution;
  distributions: Distribution[];
  template_count: number;
  singleton_templates: number;
  templates_for_90pct: number;
  top_templates: TemplateInfo[];
  rare_templates: TemplateInfo[];
  sessions: SessionSummary[];
  largest_gaps: TimeGap[];
  notes: string[];
}

export interface VolumePoint {
  ts: string;
  counts: Record<string, number>;
}

export interface VolumeSeries {
  dataset_id: string;
  bin_seconds: number;
  levels: string[];
  points: VolumePoint[];
}

export interface GroupingResult {
  variant: string;
  mode: "isolated" | "in_situ";
  lines: number;
  ga: number;
  fga: number;
  reference_groups: number;
  predicted_groups: number;
  correct_groups: number;
}

export interface GroupingError {
  kind: "merged" | "split";
  predicted: string[];
  reference: string[];
  lines: number;
}

export interface TemplateEvaluation {
  dataset_id: string;
  generated_at: string;
  config_name: string;
  config_hash: string;
  annotated_lines: number;
  matched_lines: number;
  results: GroupingResult[];
  errors: GroupingError[];
  selection_note: string;
}

export type TemplateSort = "count" | "first_seen" | "rarity";

export type Severity = "low" | "medium" | "high" | "critical";

/** One detected anomaly. `score` is a detector score, NOT a probability. */
export interface Anomaly {
  anomaly_id: string;
  dataset_id: string;
  detector: string;
  unit_type: string;
  unit_id: string;
  start_ts: string;
  end_ts: string;
  score: number;
  threshold: number;
  severity: Severity;
  title: string;
  summary: string;
  service: string | null;
  component: string | null;
  detected_at: string | null;
  metrics: Record<string, number>;
  evidence: EvidenceRef[];
}

export interface AnomalyPage {
  total: number;
  items: Anomaly[];
}

export interface AnomalyDetail {
  anomaly: Anomaly;
  events: EventSample[];
}

export interface DetectorSummary {
  detector: string;
  unit_type: string;
  is_baseline: boolean;
  anomalies: number;
  description: string;
}

export interface DetectionRun {
  dataset_id: string;
  generated_at: string;
  config_hash: string;
  config: Record<string, unknown>;
  template_config_hash: string;
  warmup: string;
  warmup_end: string | null;
  units_scored: Record<string, number>;
  detectors: DetectorSummary[];
  duration_s: number;
}

export interface Interval {
  low: number;
  high: number;
}

export interface Rate {
  k: number;
  n: number;
  value: number | null;
  ci95: Interval | null;
}

export interface DetectorScore {
  protocol: "P1" | "P2";
  detector: string;
  unit_type: string;
  segment: string;
  labelled: boolean;
  n_units: number;
  positives: number;
  flagged: number;
  tp: number;
  fp: number;
  fn: number;
  precision: Rate | null;
  recall: Rate | null;
  f1: number | null;
  alert_rate: Rate;
  median_lead_s: number | null;
  recall_at_checkpoint: Record<string, number>;
  episode_recall: Rate | null;
}

export interface LabelledUnit {
  unit_id: string;
  segment: string;
  scored: boolean;
  derived: Record<string, number>;
  detections: Record<string, Record<string, number | null>>;
}

export interface UnlabelledFinding {
  segment: string;
  template_id: string | null;
  template: string | null;
  level: string;
  count: number;
}

export interface FalsePositive {
  detector: string;
  segment: string;
  unit_id: string;
  detected_at: string | null;
  title: string;
  summary: string;
  templates: string[];
  adjacent_to_positive: boolean | null;
}

export interface DetectionEvaluation {
  dataset_id: string;
  generated_at: string;
  detection_config_hash: string;
  template_config_hash: string;
  protocols: Record<string, string>;
  warmup_end: string | null;
  scores: DetectorScore[];
  labelled_units: LabelledUnit[];
  unlabelled_findings: UnlabelledFinding[];
  false_positives: FalsePositive[];
  notes: string[];
}

export interface AnomalyQuery {
  detector?: string;
  severity?: Severity;
  include_baselines?: boolean;
  sort?: "time" | "score";
  limit?: number;
  offset?: number;
}

export interface CorrelationLink {
  source: string;
  target: string;
  basis: string[];
  note: string;
}

/** A group of correlated anomalies. Correlation, not causation. */
export interface Incident {
  incident_id: string;
  dataset_id: string;
  start_ts: string;
  end_ts: string;
  severity: Severity;
  title: string;
  summary: string;
  anomaly_ids: string[];
  services: string[];
  components: string[];
  correlation_basis: string[];
  evidence: EvidenceRef[];
  detected_at: string | null;
  links: CorrelationLink[];
}

export type GraphNodeKind = "incident" | "anomaly" | "session" | "request" | "template" | "event" | "location";

export interface GraphNode {
  id: string;
  kind: GraphNodeKind;
  label: string;
  detail: string;
}

export interface GraphEdge {
  source: string;
  target: string;
  relation: string;
  basis: string[];
  note: string;
}

export interface EvidenceGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
  truncated: boolean;
  caveat: string;
}

export interface IncidentPage {
  total: number;
  items: Incident[];
}

export interface IncidentDetail {
  incident: Incident;
  anomalies: Anomaly[];
  graph: EvidenceGraph;
}

export interface CorrelationRun {
  dataset_id: string;
  generated_at: string;
  config_hash: string;
  config: Record<string, unknown>;
  detection_config_hash: string;
  method: string;
  anomalies_grouped: number;
  baseline_anomalies_excluded: number;
  comparison_anomalies_excluded: number;
  incidents: number;
  multi_anomaly_incidents: number;
  basis_counts: Record<string, number>;
  hub_keys_excluded: Record<string, number>;
  duration_s: number;
}

export interface IncidentScore {
  segment: string;
  labelled: boolean;
  anomalies: number;
  incidents: number;
  reduction: number | null;
  incident_precision: Rate | null;
  positive_coverage: Rate | null;
  incidents_per_covered_positive: number | null;
}

/** BGL incident tier (Meghna Mandawra's Agent 4): a table lookup, not a probability. */
export type Tier = "Low" | "Med" | "High";

export interface IncidentRiskTier {
  incident_id: string;
  decided_at: string;
  tier: Tier;
  tier_now: Tier;
  upgraded_at: string | null;
  impact: "single" | "multi" | "wide";
  racks_now: string[];
  hints: string[];
  failure_type: "system/hardware" | "application/job" | "unknown";
  owner: string;
  escalated: boolean;
  earlier_same_tier: number;
  earlier_same_tier_escalated: number;
  reasons: string[];
  evidence: EvidenceRef[];
}

export interface IncidentRecovery {
  incident_id: string;
  decided_at: string;
  kind: string;
  basis: "same kind" | "all earlier incidents" | "not enough history";
  earlier: number;
  median_min: number | null;
  p25_min: number | null;
  p75_min: number | null;
  long_earlier: number;
  actual_min: number;
  evidence: EvidenceRef[];
}

export type TimelineKind =
  | "incident_start"
  | "alert"
  | "alerts_collapsed"
  | "first_sign"
  | "tier"
  | "tier_raised"
  | "expected_clear"
  | "incident_end";

export interface TimelineEvent {
  ts: string;
  known_at: string | null;
  kind: TimelineKind;
  title: string;
  detail: string;
  evidence: EvidenceRef[];
}

export interface IncidentTimeline {
  incident_id: string;
  dataset_id: string;
  start_ts: string;
  end_ts: string;
  events: TimelineEvent[];
  recovery: IncidentRecovery | null;
  tier: IncidentRiskTier | null;
  notes: string[];
}

export interface RiskTierRun {
  dataset_id: string;
  generated_at: string;
  config_hash: string;
  config: Record<string, unknown>;
  correlation_config_hash: string;
  method: string;
  tiers: IncidentRiskTier[];
  counts: Record<string, number>;
  notes: string[];
}

export interface RackScore {
  period: "dev_test" | "holdout";
  method: string;
  uses_labels: boolean;
  tp: number | null;
  fp: number | null;
  fn: number | null;
  window_precision: number | null;
  window_recall: number | null;
  window_f1: number | null;
  alert_moments_per_day: number | null;
  moments_detected: number | null;
  warned_early: number | null;
  alerts_right: number | null;
  median_warning_min: number | null;
}

export interface RackEvaluation {
  dataset_id: string;
  generated_at: string;
  rack_config_hash: string;
  split: string;
  periods: Record<string, string[]>;
  failure_moments: Record<string, number>;
  rack_windows: Record<string, number>;
  anomalous_windows: Record<string, number>;
  harmless_templates: Record<string, number>;
  scores: RackScore[];
  notes: string[];
}

export interface CorrelationEvaluation {
  dataset_id: string;
  generated_at: string;
  correlation_config_hash: string;
  scores: IncidentScore[];
  positive_incidents: Record<string, string | null>;
  notes: string[];
}

export interface IncidentQuery {
  severity?: Severity;
  basis?: string;
  min_anomalies?: number;
  sort?: "time" | "severity" | "size";
  limit?: number;
  offset?: number;
}

export interface Driver {
  feature: string;
  template_id: string | null;
  value: number;
  contribution: number;
}

export interface Forecast {
  dataset_id: string;
  scope: "system" | "session";
  scope_id: string;
  issued_at: string;
  horizon_s: number | null;
  target: string;
  /** Model or detector score; not a probability. */
  score: number | null;
  /** Percentile of the score among earlier scores (0-100); not a probability. */
  risk_index: number | null;
  warning: boolean;
  drivers: Driver[];
  evidence: EvidenceRef[];
}

export interface ForecastPage {
  total: number;
  items: Forecast[];
}

export interface RiskPoint {
  issued_at: string;
  risk_index: number | null;
  warning: boolean;
}

export interface RiskSeries {
  dataset_id: string;
  warning_threshold: number;
  points: RiskPoint[];
}

export interface Precursor {
  template_id: string;
  template: string;
  present: number;
  followed: number;
  /** null: no onset ever followed a quiet hour without the template (unbounded). */
  relative_risk: number | null;
  p_value: number;
  q_value: number;
  evidence: EvidenceRef[];
}

export interface PredictionRun {
  dataset_id: string;
  generated_at: string;
  config_hash: string;
  config: Record<string, unknown>;
  method: string;
  target_definition: string;
  horizon_s: number | null;
  forecasts: number;
  first_forecast_at: string | null;
  retrains: number;
  warnings: number;
  target_events: number;
  base_rate: number | null;
  precursors: Precursor[];
  notes: string[];
  duration_s: number;
}

export interface LeadTimeScore {
  method: string;
  threshold: number | null;
  against: "labels" | "derived_target";
  segment: string;
  labelled: boolean;
  forecasts: number;
  warnings: number;
  precision: Rate | null;
  recall: Rate | null;
  base_rate: number | null;
  lift: number | null;
  warnings_per_day: number | null;
  median_lead_s: number | null;
  lead_quartiles_s: number[];
}

export interface PredictionEvaluation {
  dataset_id: string;
  generated_at: string;
  prediction_config_hash: string;
  scores: LeadTimeScore[];
  notes: string[];
}

export type HypothesisKind =
  | "collection_gap"
  | "phase_delay"
  | "unusual_template"
  | "new_template"
  | "contention"
  | "sequence_deviation"
  | "first_failure";
export type Support = "strong" | "moderate" | "weak" | "not_supported";
export type Priority = "high" | "medium" | "low";

export interface Hypothesis {
  hypothesis_id: string;
  rank: number | null;
  kind: HypothesisKind;
  statement: string;
  subject: string;
  detail: string;
  component: string | null;
  location: string | null;
  support: Support;
  /** Approximate tail probability under the causal baseline (adjusted); not calibrated. */
  p_value: number | null;
  score: number | null;
  /** Share of the score among supported hypotheses; not a probability. */
  weight: number | null;
  first_seen: string | null;
  earliest: boolean;
  metrics: Record<string, number>;
  evidence: EvidenceRef[];
  caveat: string;
}

export interface RootCauseAnalysis {
  incident_id: string;
  dataset_id: string;
  start_ts: string;
  end_ts: string;
  severity: Severity;
  title: string;
  summary: string;
  explained: boolean;
  hypotheses: Hypothesis[];
  considered: Hypothesis[];
  templates_tested: number;
  baseline_bins: number;
  caveats: string[];
}

export interface RootCausePage {
  total: number;
  items: RootCauseAnalysis[];
}

export interface Recommendation {
  recommendation_id: string;
  dataset_id: string;
  kind: "preventive" | "corrective" | "investigation";
  title: string;
  rationale: string;
  actions: string[];
  triggered_by: EvidenceRef[];
  incident_id: string | null;
  hypothesis_id: string | null;
  playbook_id: string | null;
  priority: Priority;
  matched_on: string;
}

export interface RootCauseDetail {
  analysis: RootCauseAnalysis;
  recommendations: Recommendation[];
}

export interface RecommendationSummary {
  playbook_id: string;
  kind: Recommendation["kind"];
  title: string;
  rationale: string;
  priority: Priority;
  incidents: number;
  incident_ids: string[];
  example: Recommendation;
}

export interface RcaRun {
  dataset_id: string;
  generated_at: string;
  config_hash: string;
  config: Record<string, unknown>;
  playbook_hash: string;
  correlation_config_hash: string;
  method: string;
  incidents: number;
  explained: number;
  top_kinds: Record<string, number>;
  recommendations: number;
  playbook_hits: Record<string, number>;
  notes: string[];
  duration_s: number;
}

export interface RcaScore {
  method: string;
  top_k: number;
  incidents: number;
  hits: Rate;
}

export interface RcaEvaluation {
  dataset_id: string;
  generated_at: string;
  rca_config_hash: string;
  scores: RcaScore[];
  checks: Record<string, string>;
  notes: string[];
}

export interface RootCauseQuery {
  explained?: boolean;
  kind?: HypothesisKind;
  limit?: number;
  offset?: number;
}

// --- Phase 4b: AI advisor ---------------------------------------------------------------------

export type CitationKind =
  | "incident"
  | "anomaly"
  | "hypothesis"
  | "recommendation"
  | "event"
  | "template"
  | "session"
  | "precursor"
  | "metric"
  | "forecast"
  | "artifact";

export interface Citation {
  id: string;
  kind: CitationKind;
  ref: string;
  label: string;
  tool: string;
}

export interface ToolCall {
  tool: string;
  input: Record<string, unknown>;
  ok: boolean;
  summary: string;
}

export interface GroundingCheck {
  passed: boolean;
  cited: number;
  invalid_citations: string[];
  unsupported_numbers: string[];
  uncited: boolean;
}

export type AdvisorMode = "auto" | "claude" | "groq" | "offline";

export interface AdvisorAnswer {
  dataset_id: string;
  question: string;
  mode: "claude" | "groq" | "offline";
  model: string | null;
  answer: string;
  refused: boolean;
  citations: Citation[];
  tool_calls: ToolCall[];
  grounding: GroundingCheck;
  fallback_reason: string | null;
  generated_at: string;
  duration_s: number;
  revisions: number;
  trace: string[];
}

export interface AdvisorStatus {
  claude_configured: boolean;
  groq_configured: boolean;
  model: string;
  groq_model: string;
  default_mode: "claude" | "groq" | "offline";
  tools: { name: string; description: string }[];
  notes: string[];
}

// --- Agents (LangGraph orchestration of the pipeline stages) ---

export interface AgentStep {
  agent: string;
  role: string;
  status: "ok" | "failed" | "skipped";
  reads_labels: boolean;
  command: string;
  started_at: string;
  duration_s: number;
  summary: string;
}

export interface AgentRun {
  dataset_id: string;
  started_at: string;
  finished_at: string;
  status: "ok" | "failed";
  evaluate: boolean;
  start_from: string;
  steps: AgentStep[];
  path: string[];
  notes: string[];
}

export interface AgentNode {
  id: string;
  role: string;
  reads_labels: boolean;
  command: string | null;
}

export interface AgentEdge {
  source: string;
  target: string;
  conditional: boolean;
}

export interface AgentGraphView {
  dataset_id: string;
  nodes: AgentNode[];
  edges: AgentEdge[];
  mermaid: string;
  last_run: AgentRun | null;
  notes: string[];
}

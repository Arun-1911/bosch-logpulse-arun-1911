"""Validated contracts for analysis results exchanged between modules, the API and the advisor.

Every analytical claim carries ``EvidenceRef`` items that point at stored events, templates,
metrics or other findings, so the dashboard and advisor can always show *why*.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class EvidenceRef(_Model):
    """A pointer to something stored that supports a finding."""

    kind: Literal["event", "template", "metric", "session", "anomaly", "incident", "precursor"]
    ref: str = Field(description="Stable id, e.g. event_seq, template id, anomaly id")
    note: str = Field(default="", description="Why this item supports the finding")


class DatasetInfo(_Model):
    dataset_id: str
    name: str
    domain: str
    description: str
    label_semantics: str
    raw_available: bool
    ingested: bool
    event_count: int | None = None


class IngestStats(_Model):
    dataset_id: str
    files: dict[str, int] = Field(description="lines read per source file")
    lines_read: int
    events_parsed: int
    malformed: int = Field(description="lines that did not match the dataset header pattern")
    continuation_lines: int = Field(
        default=0, description="multi-line records folded into the previous event"
    )
    missing_timestamp: int = 0
    empty_lines: int = 0
    encoding_errors: int = Field(default=0, description="lines containing undecodable bytes (replaced)")
    unknown_level: int = Field(default=0, description="parsed lines whose level is not a known severity")
    duplicates: int = Field(default=0, description="exact duplicate raw lines (kept, flagged)")
    out_of_order: int = Field(
        default=0, description="timestamp earlier than its predecessor in the same file"
    )
    first_ts: datetime | None = None
    last_ts: datetime | None = None
    ground_truth_units: int = 0
    duration_s: float = 0.0


class Anomaly(_Model):
    anomaly_id: str
    dataset_id: str
    detector: str = Field(description="which detector produced it, e.g. lifecycle_timing")
    unit_type: str = Field(description="what is anomalous: session, window, event, template")
    unit_id: str
    start_ts: datetime
    end_ts: datetime
    score: float = Field(description="detector score; NOT a probability")
    threshold: float
    severity: Severity
    title: str
    summary: str
    service: str | None = None
    component: str | None = None
    detected_at: datetime | None = Field(
        default=None, description="when the detector would have fired in a time-ordered replay"
    )
    metrics: dict[str, float] = Field(default_factory=dict, description="observed vs baseline values")
    evidence: list[EvidenceRef]


class CorrelationLink(_Model):
    """One reason two anomalies were grouped. Correlation, not causation."""

    source: str = Field(description="anomaly id")
    target: str = Field(description="anomaly id")
    basis: list[str] = Field(description="same_session, same_request, shared_template, shared_location, ...")
    note: str = ""


class Incident(_Model):
    incident_id: str
    dataset_id: str
    start_ts: datetime
    end_ts: datetime
    severity: Severity
    title: str
    summary: str
    anomaly_ids: list[str]
    services: list[str] = []
    components: list[str] = []
    correlation_basis: list[str] = Field(description="e.g. same_session, same_request, temporal_proximity")
    evidence: list[EvidenceRef]
    detected_at: datetime | None = Field(default=None, description="earliest detection time of any member")
    links: list[CorrelationLink] = Field(default_factory=list, description="why members were grouped")


class RiskAssessment(_Model):
    dataset_id: str
    scope: str = Field(description="'component', 'service', 'session' or 'system'")
    scope_id: str
    risk_index: float = Field(ge=0, le=100, description="relative risk index - explicitly not a probability")
    level: Severity
    drivers: list[str]
    evidence: list[EvidenceRef]


class IncidentRiskTier(_Model):
    """Low / Med / High tier of one BGL incident, decided at the end of its first window (Meghna Mandawra's
    Agent 4). A table lookup, not a probability."""

    incident_id: str
    decided_at: datetime
    tier: Literal["Low", "Med", "High"]
    tier_now: Literal["Low", "Med", "High"] = Field(description="after later racks joined; hints stay fixed")
    upgraded_at: datetime | None = None
    impact: Literal["single", "multi", "wide"]
    racks_now: list[str]
    hints: list[str]
    failure_type: Literal["system/hardware", "application/job", "unknown"]
    owner: str
    escalated: bool = Field(description="outcome, known only after the incident ended; never feeds the tier")
    earlier_same_tier: int = Field(description="earlier incidents of this tier that had ended by decided_at")
    earlier_same_tier_escalated: int
    reasons: list[str]
    evidence: list[EvidenceRef]


class RiskTierRun(_Model):
    dataset_id: str
    generated_at: datetime
    config_hash: str
    config: dict
    correlation_config_hash: str
    method: str
    tiers: list[IncidentRiskTier]
    counts: dict[str, int] = Field(description="tier -> incidents")
    notes: list[str]


class IncidentRecovery(_Model):
    """How long earlier incidents of the same kind took to clear, known at this incident's first alert.
    Measured durations only; not a promise and not a probability."""

    incident_id: str
    decided_at: datetime
    kind: str = Field(description="first-ranked hypothesis kind (BGL: first_failure:<family>)")
    basis: Literal["same kind", "all earlier incidents", "not enough history"]
    earlier: int = Field(description="earlier incidents in the basis, all ended before decided_at")
    median_min: float | None
    p25_min: float | None
    p75_min: float | None
    long_earlier: int = Field(description="of those, how many lasted at least long_min minutes")
    actual_min: float = Field(description="this incident's own duration: the outcome, never an input")
    evidence: list[EvidenceRef]


class RecoveryRun(_Model):
    dataset_id: str
    generated_at: datetime
    config_hash: str
    config: dict
    rca_config_hash: str
    method: str
    estimates: list[IncidentRecovery]
    with_estimate: int
    notes: list[str]


class Recommendation(_Model):
    recommendation_id: str
    dataset_id: str
    kind: Literal["preventive", "corrective", "investigation"]
    title: str
    rationale: str
    actions: list[str]
    triggered_by: list[EvidenceRef] = Field(
        min_length=1, description="every recommendation must cite evidence"
    )
    incident_id: str | None = None
    hypothesis_id: str | None = Field(default=None, description="the root-cause hypothesis it acts on")
    playbook_id: str | None = Field(default=None, description="playbook rule that produced the wording")
    priority: Literal["high", "medium", "low"] = "medium"
    matched_on: str = Field(default="", description="what in the hypothesis matched the playbook rule")


# --- Phase 3b: templates and exploratory analytics -------------------------------------------


class TemplateInfo(_Model):
    template_id: str = Field(description="Drain cluster joined at arrival, e.g. 'T12'; stable per run")
    template: str = Field(description="final mined template text ('<*>' marks a parameter)")
    event_count: int
    share: float = Field(description="fraction of mined events with this template")
    first_seen_seq: int = Field(description="event_seq of the first event with this template")
    first_ts: datetime | None = None
    last_ts: datetime | None = None
    levels: dict[str, int] = Field(default_factory=dict, description="events per normalised level")


class TemplatePage(_Model):
    total: int
    items: list[TemplateInfo]


class EventSample(_Model):
    event_seq: int
    ts: datetime | None
    level: str | None
    component: str | None
    source_file: str
    line_no: int
    message: str | None


class TemplateDetail(_Model):
    template: TemplateInfo
    samples: list[EventSample] = Field(description="first events with this template, in time order")
    evidence: list[EvidenceRef]


class TemplateMiningRun(_Model):
    dataset_id: str
    config_name: str
    config_hash: str
    config: dict
    events_mined: int = Field(description="record heads with parse_status 'ok'")
    events_skipped: int = Field(description="continuation, malformed and empty lines (no template)")
    template_count: int
    duration_s: float
    method: str


class CountItem(_Model):
    value: str | None
    count: int


class Distribution(_Model):
    dimension: str
    distinct: int
    null_count: int
    items: list[CountItem] = Field(description="most frequent values, descending")


class NumericSummary(_Model):
    count: int
    p50: float | None
    p90: float | None
    p99: float | None
    max: float | None


class SessionSummary(_Model):
    key: str = Field(description="event column used as the session key")
    sessions: int
    events_per_session: NumericSummary
    duration_s: NumericSummary = Field(description="last minus first timestamp per key")
    multi_file: int = Field(description="keys that appear in more than one source file")


class TimeGap(_Model):
    before_seq: int = Field(description="event_seq of the last event before the gap")
    after_seq: int
    start_ts: datetime
    end_ts: datetime
    seconds: float


class DatasetOverview(_Model):
    dataset_id: str
    generated_at: datetime
    events: int
    first_ts: datetime | None
    last_ts: datetime | None
    span_s: float
    bin_seconds: int
    active_bins: int = Field(description="volume bins that contain at least one event")
    total_bins: int = Field(description="bins between first and last event")
    error_share: float = Field(description="fraction of events with level ERROR or CRITICAL")
    levels: Distribution
    distributions: list[Distribution]
    template_count: int
    singleton_templates: int
    templates_for_90pct: int = Field(description="fewest templates that cover 90% of mined events")
    top_templates: list[TemplateInfo]
    rare_templates: list[TemplateInfo] = Field(description="templates seen at most 3 times")
    sessions: list[SessionSummary]
    largest_gaps: list[TimeGap]
    notes: list[str] = Field(description="caveats a reader needs to interpret these numbers")


class VolumePoint(_Model):
    ts: datetime
    counts: dict[str, int]


class VolumeSeries(_Model):
    dataset_id: str
    bin_seconds: int
    levels: list[str]
    points: list[VolumePoint] = Field(description="non-empty bins only; missing bins had no events")


class GroupingResult(_Model):
    variant: str = Field(description="annotation set: 'loghub' or 'corrected'")
    mode: Literal["isolated", "in_situ"] = Field(
        description="isolated: miner re-run on the 2k sample alone (benchmark-comparable); "
        "in_situ: template ids from the full-dataset run, restricted to the annotated lines"
    )
    lines: int
    ga: float
    fga: float
    reference_groups: int
    predicted_groups: int
    correct_groups: int


class GroupingError(_Model):
    kind: Literal["merged", "split"]
    predicted: list[str] = Field(description="predicted template ids involved")
    reference: list[str] = Field(description="reference templates involved")
    lines: int


class TemplateEvaluation(_Model):
    dataset_id: str
    generated_at: datetime
    config_name: str
    config_hash: str
    annotated_lines: int
    matched_lines: int = Field(description="annotated lines found in stored events (timestamp + message)")
    results: list[GroupingResult]
    errors: list[GroupingError] = Field(description="in-situ grouping errors against the corrected set")
    selection_note: str


# --- Phase 3c: anomaly detection and its evaluation -----------------------------------------


class AnomalyPage(_Model):
    total: int
    items: list[Anomaly]


class AnomalyDetail(_Model):
    anomaly: Anomaly
    events: list[EventSample] = Field(description="the evidence events, resolved from their event_seq")


class DetectorSummary(_Model):
    detector: str
    unit_type: str
    is_baseline: bool
    anomalies: int
    description: str


class DetectionRun(_Model):
    dataset_id: str
    generated_at: datetime
    config_hash: str
    config: dict
    template_config_hash: str
    warmup: str = Field(description="what was excluded as warm-up, in words")
    warmup_end: datetime | None = None
    units_scored: dict[str, int] = Field(description="lifecycles or windows scored, per unit type")
    detectors: list[DetectorSummary]
    duration_s: float


class Interval(_Model):
    low: float
    high: float


class Rate(_Model):
    k: int
    n: int
    value: float | None
    ci95: Interval | None = Field(description="Clopper-Pearson exact interval")


class DetectorScore(_Model):
    protocol: Literal["P1", "P2"]
    detector: str
    unit_type: str
    segment: str = Field(description="population scored, e.g. a log slice")
    labelled: bool = Field(description="False: no labels here; flagged units are reported as an alert rate")
    n_units: int
    positives: int
    flagged: int
    tp: int
    fp: int
    fn: int
    precision: Rate | None
    recall: Rate | None
    f1: float | None
    alert_rate: Rate = Field(description="flagged / scored units among units not labelled positive")
    median_lead_s: float | None = Field(description="median seconds from alert to build completion (TPs)")
    recall_at_checkpoint: dict[str, float] = Field(default_factory=dict)
    episode_recall: Rate | None = None


class LabelledUnit(_Model):
    unit_id: str
    segment: str
    scored: bool = Field(description="False if it started during the warm-up")
    derived: dict[str, float] = Field(default_factory=dict, description="values derived from message text")
    detections: dict[str, dict[str, float | None]] = Field(
        description="detector -> {score, lead_s} for detectors that flagged it (protocol P1)"
    )


class UnlabelledFinding(_Model):
    segment: str
    template_id: str | None
    template: str | None
    level: str
    count: int


class FalsePositive(_Model):
    """A stored alert on a labelled unit that is not labelled positive (labelled segments only)."""

    detector: str
    segment: str
    unit_id: str
    detected_at: datetime | None
    title: str
    summary: str
    templates: list[str] = Field(default_factory=list, description="template ids the alert cites")
    adjacent_to_positive: bool | None = Field(
        default=None, description="window units: the bin before or after is labelled positive"
    )


class DetectionEvaluation(_Model):
    dataset_id: str
    generated_at: datetime
    detection_config_hash: str
    template_config_hash: str
    protocols: dict[str, str] = Field(description="protocol id -> what it means")
    warmup_end: datetime | None
    scores: list[DetectorScore]
    labelled_units: list[LabelledUnit]
    unlabelled_findings: list[UnlabelledFinding]
    false_positives: list[FalsePositive] = Field(
        default_factory=list, description="P1 alerts of label-free detectors on units not labelled positive"
    )
    notes: list[str]


class RackScore(_Model):
    """One method on one period of the BGL per-rack evaluation (ported from Meghna Mandawra's scoring)."""

    period: Literal["dev_test", "holdout"]
    method: str = Field(
        description="rack_suspicious_errors, label_trained_harmless, any_error_line, random_times"
    )
    uses_labels: bool = Field(description="True only for the comparison row whose harmless list read labels")
    tp: int | None = None
    fp: int | None = None
    fn: int | None = None
    window_precision: float | None = None
    window_recall: float | None = None
    window_f1: float | None = None
    alert_moments_per_day: float | None = None
    moments_detected: float | None = Field(None, description="share of failure moments with an alert")
    warned_early: float | None = Field(None, description="share of failure moments alerted before they began")
    alerts_right: float | None = Field(
        None, description="share of alerts on a rack that was failing or about to"
    )
    median_warning_min: float | None = None


class RackEvaluation(_Model):
    dataset_id: str
    generated_at: datetime
    rack_config_hash: str
    split: datetime = Field(description="end of the calibration part; every score is after it")
    periods: dict[str, list[datetime]] = Field(description="period -> [start, end)")
    failure_moments: dict[str, int]
    rack_windows: dict[str, int] = Field(description="period -> rack x 5-minute windows scored")
    anomalous_windows: dict[str, int]
    harmless_templates: dict[str, int] = Field(description="label_free / label_trained -> list length")
    scores: list[RackScore]
    notes: list[str]


# --- Phase 3d: correlation and evidence graph -------------------------------------------------


class GraphNode(_Model):
    id: str = Field(description="'{kind}:{ref}', unique within the graph")
    kind: Literal["incident", "anomaly", "session", "request", "template", "event", "location"]
    label: str
    detail: str = ""


class GraphEdge(_Model):
    source: str
    target: str
    relation: Literal[
        "contains",
        "about",
        "evidenced_by",
        "involves",
        "located_on",
        "uses_request",
        "logged_by",
        "correlated_with",
    ]
    basis: list[str] = Field(default_factory=list, description="for correlated_with: why")
    note: str = ""


class EvidenceGraph(_Model):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    truncated: bool = Field(description="True if node caps dropped some evidence")
    caveat: str


class IncidentPage(_Model):
    total: int
    items: list[Incident]


class IncidentDetail(_Model):
    incident: Incident
    anomalies: list[Anomaly]
    graph: EvidenceGraph


class TimelineEvent(_Model):
    """One moment in an incident. known_at says when LogPulse could have shown it during a live replay;
    None marks retrospective results (root-cause analysis reads the whole incident)."""

    ts: datetime
    known_at: datetime | None
    kind: Literal[
        "incident_start",
        "alert",
        "alerts_collapsed",
        "first_sign",
        "tier",
        "tier_raised",
        "expected_clear",
        "incident_end",
    ]
    title: str
    detail: str = ""
    evidence: list[EvidenceRef] = Field(default_factory=list)


class IncidentTimeline(_Model):
    incident_id: str
    dataset_id: str
    start_ts: datetime
    end_ts: datetime
    events: list[TimelineEvent]
    recovery: IncidentRecovery | None = None
    tier: IncidentRiskTier | None = None
    notes: list[str]


class CorrelationRun(_Model):
    dataset_id: str
    generated_at: datetime
    config_hash: str
    config: dict
    detection_config_hash: str
    method: str
    anomalies_grouped: int
    baseline_anomalies_excluded: int
    comparison_anomalies_excluded: int = Field(
        0,
        description="detectors kept only for comparison (BGL window detectors beside rack alerts)",
    )
    incidents: int
    multi_anomaly_incidents: int
    basis_counts: dict[str, int] = Field(description="links per basis")
    hub_keys_excluded: dict[str, int] = Field(description="request ids shared by too many sessions -> count")
    duration_s: float


class IncidentScore(_Model):
    segment: str
    labelled: bool
    anomalies: int
    incidents: int
    reduction: float | None = Field(description="anomalies per incident")
    incident_precision: Rate | None = Field(description="incidents that touch a labelled positive")
    positive_coverage: Rate | None = Field(
        description="labelled positives (units or episodes) inside an incident"
    )
    incidents_per_covered_positive: float | None = None


class CorrelationEvaluation(_Model):
    dataset_id: str
    generated_at: datetime
    correlation_config_hash: str
    scores: list[IncidentScore]
    positive_incidents: dict[str, str | None] = Field(
        default_factory=dict, description="labelled unit -> incident containing it (OpenStack)"
    )
    notes: list[str]


# --- Phase 3e: prediction ---------------------------------------------------------------------


class Driver(_Model):
    """One feature's contribution to a forecast score (standardised value x model weight)."""

    feature: str
    template_id: str | None = None
    value: float = Field(description="raw feature value at the forecast origin")
    contribution: float


class Forecast(_Model):
    dataset_id: str
    scope: Literal["system", "session"]
    scope_id: str
    issued_at: datetime = Field(description="when the forecast could have been made in a time-ordered replay")
    horizon_s: float | None = Field(description="look-ahead window; None = until the build ends")
    target: str = Field(description="what is forecast, in words")
    score: float | None = Field(description="model or detector score; NOT a probability")
    risk_index: float | None = Field(
        default=None,
        ge=0,
        le=100,
        description="percentile of this score among earlier scores; not a probability",
    )
    warning: bool
    drivers: list[Driver] = Field(default_factory=list)
    evidence: list[EvidenceRef] = Field(default_factory=list)


class ForecastPage(_Model):
    total: int
    items: list[Forecast]


class RiskPoint(_Model):
    issued_at: datetime
    risk_index: float | None
    warning: bool


class RiskSeries(_Model):
    dataset_id: str
    warning_threshold: float
    points: list[RiskPoint]


class Precursor(_Model):
    template_id: str
    template: str
    present: int = Field(description="quiet hours in which the template appeared")
    followed: int = Field(
        description="... of which were followed by a severe-activity onset within the horizon"
    )
    relative_risk: float | None = Field(
        description="P(onset | present) / P(onset | absent); null when no onset followed an absent hour"
    )
    p_value: float
    q_value: float = Field(description="Benjamini-Hochberg adjusted")
    evidence: list[EvidenceRef]


class PredictionRun(_Model):
    dataset_id: str
    generated_at: datetime
    config_hash: str
    config: dict
    method: str
    target_definition: str
    horizon_s: float | None
    forecasts: int = Field(description="scored forecasts (warm-up hours are stored with a null score)")
    first_forecast_at: datetime | None
    retrains: int
    warnings: int
    target_events: int = Field(
        description="label-free target events (onsets / slow builds) in the scored period"
    )
    base_rate: float | None = Field(description="share of forecasts whose window contained a target event")
    precursors: list[Precursor] = Field(default_factory=list)
    notes: list[str]
    duration_s: float


class LeadTimeScore(_Model):
    method: str = Field(description="model at a risk threshold, or a baseline")
    threshold: float | None
    against: Literal["labels", "derived_target"]
    segment: str
    labelled: bool
    forecasts: int
    warnings: int
    precision: Rate | None = Field(description="warnings whose window contains an event")
    recall: Rate | None = Field(description="events preceded by at least one warning")
    base_rate: float | None = Field(description="share of all forecast windows containing an event")
    lift: float | None = Field(description="precision / base_rate")
    warnings_per_day: float | None
    median_lead_s: float | None
    lead_quartiles_s: list[float] = Field(default_factory=list)


class PredictionEvaluation(_Model):
    dataset_id: str
    generated_at: datetime
    prediction_config_hash: str
    scores: list[LeadTimeScore]
    notes: list[str]


# --- Phase 4a: root cause and recommendations -------------------------------------------------

HypothesisKind = Literal[
    "collection_gap",
    "phase_delay",
    "unusual_template",
    "new_template",
    "contention",
    "sequence_deviation",
    "first_failure",
]
Support = Literal["strong", "moderate", "weak", "not_supported"]


class Hypothesis(_Model):
    """One candidate explanation for an incident, tested against data from before the incident."""

    hypothesis_id: str
    rank: int | None = Field(description="1 = first place to look; None when not supported")
    kind: HypothesisKind
    statement: str
    subject: str = Field(description="phase name, template id, instance or gap")
    detail: str = Field(default="", description="template text or phase span")
    component: str | None = None
    location: str | None = Field(default=None, description="BGL rack-midplane (or node) holding its lines")
    support: Support
    p_value: float | None = Field(
        description="approximate tail probability under the causal baseline, adjusted for the number "
        "of templates tested; None for data-quality checks"
    )
    score: float | None = Field(description="-log10(p_value), used for ranking only")
    weight: float | None = Field(
        default=None, description="share of the score among supported hypotheses; NOT a probability"
    )
    first_seen: datetime | None = None
    earliest: bool = Field(default=False, description="earliest unusual signal among the hypotheses")
    metrics: dict[str, float] = Field(default_factory=dict)
    evidence: list[EvidenceRef] = Field(min_length=1)
    caveat: str = ""


class RootCauseAnalysis(_Model):
    incident_id: str
    dataset_id: str
    start_ts: datetime
    end_ts: datetime
    severity: Severity
    title: str
    summary: str
    explained: bool = Field(description="at least one hypothesis with strong or moderate support")
    hypotheses: list[Hypothesis] = Field(description="supported hypotheses, ranked")
    considered: list[Hypothesis] = Field(description="checked and not supported, with the evidence")
    templates_tested: int
    baseline_bins: int = Field(description="analysis bins before the incident used as the baseline")
    caveats: list[str]


class RootCausePage(_Model):
    total: int
    items: list[RootCauseAnalysis]


class RootCauseDetail(_Model):
    analysis: RootCauseAnalysis
    recommendations: list[Recommendation]


class RecommendationSummary(_Model):
    """One playbook rule aggregated over the incidents that triggered it."""

    playbook_id: str
    kind: Literal["preventive", "corrective", "investigation"]
    title: str
    rationale: str
    priority: Literal["high", "medium", "low"] = Field(description="highest priority among its incidents")
    incidents: int
    incident_ids: list[str] = Field(description="up to 20, most severe first")
    example: Recommendation = Field(description="the highest-priority instance, with its evidence")


class RcaRun(_Model):
    dataset_id: str
    generated_at: datetime
    config_hash: str
    config: dict
    playbook_hash: str
    correlation_config_hash: str
    method: str
    incidents: int
    explained: int
    top_kinds: dict[str, int] = Field(description="kind of the first-ranked hypothesis, per incident")
    recommendations: int
    playbook_hits: dict[str, int]
    notes: list[str]
    duration_s: float


class RecoveryScore(_Model):
    method: str
    scored: int = Field(description="incidents that had an estimate")
    within_middle_half: Rate = Field(description="actual duration inside the 25th-75th percentile range")
    median_abs_error_min: float | None
    mean_abs_error_min: float | None


class RecoveryEvaluation(_Model):
    """Expected time to clear against the measured durations (no labels)."""

    dataset_id: str
    generated_at: datetime
    recovery_config_hash: str
    incidents: int
    scores: list[RecoveryScore]
    notes: list[str]


class RcaScore(_Model):
    method: str
    top_k: int
    incidents: int = Field(description="incidents whose window holds labelled lines (scorable)")
    hits: Rate = Field(description="incidents where a top-k pick points at the dominant labelled category")


class RcaEvaluation(_Model):
    dataset_id: str
    generated_at: datetime
    rca_config_hash: str
    scores: list[RcaScore]
    checks: dict[str, str] = Field(
        default_factory=dict, description="per labelled unit: what the analysis says (unverifiable)"
    )
    notes: list[str]


# --- Phase 4b: AI advisor ---------------------------------------------------------------------

CitationKind = Literal[
    "incident",
    "anomaly",
    "hypothesis",
    "recommendation",
    "event",
    "template",
    "session",
    "precursor",
    "metric",
    "forecast",
    "artifact",
]


class Citation(_Model):
    """A stored item an advisor answer may cite, as returned by one of its tools."""

    id: str = Field(description="'{kind}:{ref}', written in answers as [kind:ref]")
    kind: CitationKind
    ref: str
    label: str = Field(description="short human-readable description")
    tool: str = Field(description="the tool whose result contained it")


class ToolCall(_Model):
    tool: str
    input: dict
    ok: bool
    summary: str = Field(description="what the tool returned, in a few words")


class GroundingCheck(_Model):
    """Checks run on every answer before it is returned. They test grounding, not correctness."""

    passed: bool
    cited: int = Field(description="distinct valid citations in the answer")
    invalid_citations: list[str] = Field(description="cited ids that no tool returned in this answer")
    unsupported_numbers: list[str] = Field(description="numbers in the answer found in no tool result")
    uncited: bool = Field(description="True if a non-refusal answer cites nothing")


class AdvisorAnswer(_Model):
    dataset_id: str
    question: str
    mode: Literal["claude", "groq", "offline"]
    model: str | None = Field(description="model id that answered; None offline")
    answer: str = Field(description="plain text with [kind:ref] citation markers")
    refused: bool = Field(description="True if the stored results cannot answer the question")
    citations: list[Citation] = Field(description="valid citations used in the answer, in order")
    tool_calls: list[ToolCall]
    grounding: GroundingCheck
    fallback_reason: str | None = Field(
        default=None, description="why a model-backed advisor was not used, if one was asked for"
    )
    generated_at: datetime
    duration_s: float
    revisions: int = Field(
        default=0, description="times Claude was asked to fix an answer that failed the grounding check"
    )
    trace: list[str] = Field(
        default_factory=list, description="advisor graph nodes visited, in order (Claude mode only)"
    )


class AdvisorTool(_Model):
    name: str
    description: str


class AdvisorStatus(_Model):
    claude_configured: bool = Field(description="credentials for the Claude API were found")
    groq_configured: bool = Field(description="a Groq (OpenAI-compatible) API key was found")
    model: str = Field(description="Claude model id")
    groq_model: str
    default_mode: Literal["claude", "groq", "offline"]
    tools: list[AdvisorTool]
    notes: list[str]


# --- Agents (LangGraph orchestration of the pipeline stages) ---


class AgentStep(_Model):
    """One agent's turn in a pipeline run."""

    agent: str
    role: str
    status: Literal["ok", "failed", "skipped"]
    reads_labels: bool = Field(description="True only for the evaluator, which scores results against labels")
    command: str = Field(description="the CLI command that does the same work")
    started_at: datetime
    duration_s: float
    summary: str


class AgentRun(_Model):
    """The last run of the agent graph for one dataset."""

    dataset_id: str
    started_at: datetime
    finished_at: datetime
    status: Literal["ok", "failed"]
    evaluate: bool = Field(description="whether the evaluator ran after the analysis agents")
    start_from: str = Field(description="first analysis agent of the run")
    steps: list[AgentStep]
    path: list[str] = Field(description="graph nodes visited in order")
    notes: list[str]


class AgentNode(_Model):
    id: str
    role: str
    reads_labels: bool
    command: str | None


class AgentEdge(_Model):
    source: str
    target: str
    conditional: bool = Field(description="True if the supervisor chooses this edge at run time")


class AgentGraphView(_Model):
    """The compiled agent graph, and the last run for this dataset if there is one."""

    dataset_id: str
    nodes: list[AgentNode]
    edges: list[AgentEdge]
    mermaid: str
    last_run: AgentRun | None
    notes: list[str]

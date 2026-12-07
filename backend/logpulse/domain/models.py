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
    evidence: list[EvidenceRef]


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


class RiskAssessment(_Model):
    dataset_id: str
    scope: str = Field(description="'component', 'service', 'session' or 'system'")
    scope_id: str
    risk_index: float = Field(ge=0, le=100, description="relative risk index - explicitly not a probability")
    level: Severity
    drivers: list[str]
    evidence: list[EvidenceRef]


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

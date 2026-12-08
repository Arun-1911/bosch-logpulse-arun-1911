"""Read-only tools the advisor answers from. Both the Claude agent and the offline advisor use them.

Every tool reads stored analysis results for **one** dataset (the toolbox is bound to it, so datasets
are never mixed) and tags each fact it returns with a citation id ``kind:ref``. Answers may cite only
ids that a tool returned while answering. Labels are never read here: evaluation results come from
the stored artifacts that ``logpulse.evaluation`` wrote.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from logpulse.analytics import read as analytics_read
from logpulse.analytics.overview import ARTIFACT as OVERVIEW
from logpulse.correlation import read as correlation_read
from logpulse.correlation.pipeline import ARTIFACT as CORRELATION_RUN
from logpulse.datasets.registry import DATASETS
from logpulse.detection import read as detection_read
from logpulse.detection.pipeline import ARTIFACT as DETECTION_RUN
from logpulse.domain.models import (
    Citation,
    CitationKind,
    CorrelationEvaluation,
    CorrelationRun,
    DatasetOverview,
    DetectionEvaluation,
    DetectionRun,
    Forecast,
    PredictionEvaluation,
    PredictionRun,
    Rate,
    RcaEvaluation,
    RcaRun,
    RecoveryEvaluation,
    RootCauseAnalysis,
    TemplateEvaluation,
    ToolCall,
)
from logpulse.evaluation.correlation import ARTIFACT as CORRELATION_EVAL
from logpulse.evaluation.detection import ARTIFACT as DETECTION_EVAL
from logpulse.evaluation.prediction import ARTIFACT as PREDICTION_EVAL
from logpulse.evaluation.rca import ARTIFACT as RCA_EVAL
from logpulse.evaluation.recovery import ARTIFACT as RECOVERY_EVAL
from logpulse.evaluation.templates import ARTIFACT as TEMPLATE_EVAL
from logpulse.prediction.pipeline import ARTIFACT as PREDICTION_RUN
from logpulse.rca import read as rca_read
from logpulse.rca.pipeline import ARTIFACT as RCA_RUN
from logpulse.recovery.config import DEFAULT as RECOVERY_CFG
from logpulse.storage import db

Severity = Literal["critical", "high", "medium", "low"]
EvaluationArea = Literal["templates", "detection", "correlation", "prediction", "rca", "recovery"]
MAX_LIST = 20

_EVALUATIONS: dict[str, tuple[str, type[BaseModel], str]] = {
    "templates": (TEMPLATE_EVAL, TemplateEvaluation, "logpulse evaluate-templates"),
    "detection": (DETECTION_EVAL, DetectionEvaluation, "logpulse evaluate-detection"),
    "correlation": (CORRELATION_EVAL, CorrelationEvaluation, "logpulse evaluate-correlation"),
    "prediction": (PREDICTION_EVAL, PredictionEvaluation, "logpulse evaluate-prediction"),
    "rca": (RCA_EVAL, RcaEvaluation, "logpulse evaluate-rca"),
    "recovery": (RECOVERY_EVAL, RecoveryEvaluation, "logpulse evaluate-rca"),
}
_EVIDENCE_KINDS: set[str] = {"event", "template", "metric", "session", "anomaly", "incident", "precursor"}


class ToolError(Exception):
    """A tool could not answer (unknown id, stage not run). The message is shown to the model."""


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class NoArgs(_Args):
    pass


class ListIncidentsArgs(_Args):
    severity: Severity | None = Field(default=None, description="only incidents of this severity")
    explained_only: bool = Field(
        default=False, description="only incidents with a strongly or moderately supported root cause"
    )
    limit: int = Field(default=10, ge=1, le=MAX_LIST)


class IncidentArgs(_Args):
    incident_id: str = Field(pattern=r"^INC-\d{4,}$", description="e.g. INC-0003")


class ListAnomaliesArgs(_Args):
    detector: str | None = Field(default=None, description="detector name from dataset_summary")
    severity: Severity | None = None
    limit: int = Field(default=10, ge=1, le=MAX_LIST)


class EvaluationArgs(_Args):
    area: EvaluationArea


class SearchTemplatesArgs(_Args):
    text: str = Field(min_length=2, max_length=100, description="substring of the template text, or an id")
    limit: int = Field(default=5, ge=1, le=10)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args: type[_Args]
    fn: Callable[[Toolbox, Any], dict]

    def schema(self) -> dict:
        """JSON schema for the Claude API (strict tool use needs no extra keys and all fields required)."""
        raw = self.args.model_json_schema()
        props = {}
        for name, prop in raw.get("properties", {}).items():
            props[name] = _strict_property(prop)
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": props,
                "required": list(props),
                "additionalProperties": False,
            },
            "strict": True,
        }


def _strict_property(prop: dict) -> dict:
    """Pydantic schema -> strict-mode schema: optional fields become nullable, unsupported keys dropped."""
    out: dict[str, Any] = {}
    limits = [f"{k} {prop[k]}" for k in ("minimum", "maximum", "pattern") if k in prop]
    text = "; ".join(filter(None, [prop.get("description", ""), ", ".join(limits)]))
    if text:
        out["description"] = text
    options = prop.get("anyOf", [prop])
    types, enum = [], None
    for opt in options:
        if opt.get("type") == "null":
            types.append("null")
        else:
            types.append(opt["type"])
            enum = opt.get("enum", enum)
    out["type"] = types[0] if len(types) == 1 else types
    if enum is not None:
        out["enum"] = [*enum, None] if "null" in types else enum
    return out


class Toolbox:
    """Tools bound to one dataset and one read-only connection; records calls and citations."""

    def __init__(self, con: duckdb.DuckDBPyConnection, dataset_id: str) -> None:
        if dataset_id not in DATASETS:
            raise ValueError(f"Unknown dataset '{dataset_id}'")
        self.con = con
        self.dataset_id = dataset_id
        self.calls: list[ToolCall] = []
        self.citations: dict[str, Citation] = {}
        self.outputs: list[str] = []
        self._tool = ""

    # -- used by the tools -------------------------------------------------------------------

    def cite(self, kind: CitationKind, ref: str, label: str) -> str:
        cid = f"{kind}:{ref}"
        if cid not in self.citations:
            self.citations[cid] = Citation(id=cid, kind=kind, ref=ref, label=label[:200], tool=self._tool)
        return cid

    def artifact[M: BaseModel](self, kind: str, model: type[M], command: str) -> M:
        found = db.get_artifact(self.con, self.dataset_id, kind, model)
        if found is None:
            raise ToolError(
                f"Not available: '{kind}' has not been computed for {self.dataset_id}. "
                f"Run: {command} {self.dataset_id}"
            )
        return found

    def maybe_artifact[M: BaseModel](self, kind: str, model: type[M]) -> M | None:
        return db.get_artifact(self.con, self.dataset_id, kind, model)

    # -- used by the agents ------------------------------------------------------------------

    def run(self, name: str, args: dict | None) -> tuple[str, bool]:
        """Run a tool; return (JSON text for the model, is_error). Never raises for bad input."""
        spec = TOOLS.get(name)
        args = args or {}
        if spec is None:
            return self._record(name, args, False, f"Unknown tool '{name}'. Available: {', '.join(TOOLS)}")
        try:
            parsed = spec.args.model_validate({k: v for k, v in args.items() if v is not None})
        except ValidationError as exc:
            return self._record(name, args, False, f"Invalid input: {exc.errors(include_url=False)}")
        self._tool = name
        try:
            data = spec.fn(self, parsed)
        except ToolError as exc:
            return self._record(name, args, False, str(exc))
        text = json.dumps(_clean(data), ensure_ascii=False, default=str)
        self.outputs.append(text)
        self.calls.append(ToolCall(tool=name, input=args, ok=True, summary=str(data.get("summary", ""))))
        return text, False

    def call(self, name: str, args: dict | None = None) -> dict:
        """Run a tool and return its result as data ({'error': ...} on failure). Used offline."""
        text, _ = self.run(name, args)
        return json.loads(text)

    def _record(self, name: str, args: dict, ok: bool, message: str) -> tuple[str, bool]:
        self.calls.append(ToolCall(tool=name, input=args, ok=ok, summary=message[:200]))
        return json.dumps({"error": message}), True


def _clean(value: Any) -> Any:
    """Round floats so the model quotes the same digits the number check sees; drop NaN."""
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        if value != 0 and abs(value) < 1e-3:
            return float(f"{value:.2g}")
        return round(value, 3)
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_clean(v) for v in value]
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    return value


def _rate(r: Rate | None) -> dict | None:
    if r is None:
        return None
    out: dict[str, Any] = {"k": r.k, "n": r.n, "value": r.value}
    if r.ci95 is not None:
        out["ci95"] = [r.ci95.low, r.ci95.high]
    return out


def _evidence(tb: Toolbox, refs: list, limit: int = 3) -> list[dict]:
    out = []
    for e in refs[:limit]:
        if e.kind in _EVIDENCE_KINDS:
            out.append({"cite": tb.cite(e.kind, e.ref, e.note or f"{e.kind} {e.ref}"), "note": e.note})
    return out


def _analyses(tb: Toolbox) -> dict[str, RootCauseAnalysis]:
    rows = tb.con.execute(
        "SELECT incident_id, payload_json FROM root_causes WHERE dataset_id = ?", [tb.dataset_id]
    ).fetchall()
    return {r[0]: RootCauseAnalysis.model_validate_json(r[1]) for r in rows}


# --- tools ----------------------------------------------------------------------------------------


def dataset_summary(tb: Toolbox, _: NoArgs) -> dict:
    spec = DATASETS[tb.dataset_id]
    out: dict[str, Any] = {"dataset": spec.name, "dataset_id": tb.dataset_id}
    ov = tb.maybe_artifact(OVERVIEW, DatasetOverview)
    if ov is None:
        raise ToolError(f"{tb.dataset_id} has not been analysed. Run: logpulse analyse {tb.dataset_id}")
    out["logs"] = {
        "cite": tb.cite("artifact", OVERVIEW, "exploratory overview"),
        "events": ov.events,
        "first_event": ov.first_ts,
        "last_event": ov.last_ts,
        "error_or_critical_share": ov.error_share,
        "templates": ov.template_count,
    }
    det = tb.maybe_artifact(DETECTION_RUN, DetectionRun)
    out["detection"] = (
        {
            "cite": tb.cite("artifact", DETECTION_RUN, "anomaly detection run"),
            "detectors": [
                {"detector": d.detector, "anomalies": d.anomalies, "is_baseline": d.is_baseline}
                for d in det.detectors
            ],
        }
        if det
        else "not run"
    )
    cor = tb.maybe_artifact(CORRELATION_RUN, CorrelationRun)
    if cor:
        sev = Counter(
            r[0]
            for r in tb.con.execute(
                "SELECT severity FROM incidents WHERE dataset_id = ?", [tb.dataset_id]
            ).fetchall()
        )
        out["incidents"] = {
            "cite": tb.cite("artifact", CORRELATION_RUN, "correlation run"),
            "incidents": cor.incidents,
            "by_severity": dict(sev),
            "anomalies_grouped": cor.anomalies_grouped,
        }
    else:
        out["incidents"] = "not run"
    pred = tb.maybe_artifact(PREDICTION_RUN, PredictionRun)
    out["prediction"] = (
        {
            "cite": tb.cite("artifact", PREDICTION_RUN, "prediction run"),
            "target": pred.target_definition,
            "forecasts": pred.forecasts,
            "warnings": pred.warnings,
        }
        if pred
        else "not run"
    )
    rca = tb.maybe_artifact(RCA_RUN, RcaRun)
    out["root_cause"] = (
        {
            "cite": tb.cite("artifact", RCA_RUN, "root-cause analysis run"),
            "incidents_analysed": rca.incidents,
            "explained": rca.explained,
            "first_ranked_kinds": rca.top_kinds,
            "recommendations": rca.recommendations,
        }
        if rca
        else "not run"
    )
    out["summary"] = f"{ov.events} events" + (f", {cor.incidents} incidents" if cor else "")
    return out


def list_incidents(tb: Toolbox, a: ListIncidentsArgs) -> dict:
    page = correlation_read.incidents_page(
        tb.con, tb.dataset_id, severity=a.severity, sort="severity", limit=10_000
    )
    if page.total == 0 and a.severity is None:
        raise ToolError(f"No incidents for {tb.dataset_id}. Run: logpulse correlate {tb.dataset_id}")
    analyses = _analyses(tb)
    explained = {i for i, an in analyses.items() if an.explained}
    candidates = [i for i in page.items if not a.explained_only or i.incident_id in explained]
    items = []
    for inc in candidates[: a.limit]:
        an = analyses.get(inc.incident_id)
        item: dict[str, Any] = {
            "cite": tb.cite("incident", inc.incident_id, inc.title),
            "incident_id": inc.incident_id,
            "title": inc.title,
            "severity": inc.severity.value,
            "start": inc.start_ts,
            "end": inc.end_ts,
            "anomalies": len(inc.anomaly_ids),
            "grouped_by": inc.correlation_basis,
        }
        if an is None:
            item["root_cause"] = "not analysed"
        elif not an.hypotheses:
            item["root_cause"] = "unexplained: no hypothesis is supported"
        else:
            h = an.hypotheses[0]
            item["root_cause"] = {
                "cite": tb.cite("hypothesis", h.hypothesis_id, h.statement),
                "statement": h.statement,
                "support": h.support,
            }
        items.append(item)
    return {
        "order": "most severe first",
        "matching_incidents": len(candidates),
        "shown": len(items),
        "incidents": items,
        "summary": f"{len(items)} of {len(candidates)} incidents",
    }


def get_incident(tb: Toolbox, a: IncidentArgs) -> dict:
    detail = correlation_read.incident_detail(tb.con, tb.dataset_id, a.incident_id)
    if detail is None:
        raise ToolError(f"No incident '{a.incident_id}' in {tb.dataset_id}. Use list_incidents to find ids.")
    inc = detail.incident
    out: dict[str, Any] = {
        "incident": {
            "cite": tb.cite("incident", inc.incident_id, inc.title),
            "title": inc.title,
            "severity": inc.severity.value,
            "start": inc.start_ts,
            "end": inc.end_ts,
            "first_detected": inc.detected_at,
            "summary": inc.summary,
            "grouped_by": inc.correlation_basis,
            "note": "Members are grouped by shared ids, templates or location plus time: correlation, "
            "not causation.",
        },
        "anomalies": [
            {
                "cite": tb.cite("anomaly", an.anomaly_id, an.title),
                "detector": an.detector,
                "title": an.title,
                "severity": an.severity.value,
                "score": an.score,
                "threshold": an.threshold,
            }
            for an in detail.anomalies[:10]
        ],
        "anomalies_total": len(detail.anomalies),
    }
    rc = rca_read.analysis_detail(tb.con, tb.dataset_id, a.incident_id)
    if rc is None:
        out["root_cause"] = "not analysed (run: logpulse rca)"
    else:
        an = rc.analysis
        out["root_cause"] = {
            "summary": an.summary,
            "explained": an.explained,
            "hypotheses": [
                {
                    "cite": tb.cite("hypothesis", h.hypothesis_id, h.statement),
                    "rank": h.rank,
                    "kind": h.kind,
                    "statement": h.statement,
                    "support": h.support,
                    "p_value": h.p_value,
                    "share_of_ranking_score": h.weight,
                    "evidence": _evidence(tb, h.evidence),
                    "caveat": h.caveat,
                }
                for h in an.hypotheses
            ],
            "ruled_out": [
                {"cite": tb.cite("hypothesis", h.hypothesis_id, h.statement), "statement": h.statement}
                for h in an.considered[:6]
            ],
            "caveats": an.caveats,
            "meaning": "p-values are approximate and rank hypotheses; neither p nor the share of the "
            "ranking score is the probability that a hypothesis is the cause.",
        }
        out["recommendations"] = [
            {
                "cite": tb.cite("recommendation", r.recommendation_id, r.title),
                "title": r.title,
                "kind": r.kind,
                "priority": r.priority,
                "acts_on": r.hypothesis_id,
                "actions": r.actions,
                "rationale": r.rationale,
            }
            for r in rc.recommendations
        ]
    tl = correlation_read.incident_timeline(tb.con, tb.dataset_id, a.incident_id)
    if tl is not None and tl.tier is not None:
        t = tl.tier
        out["risk_tier"] = {
            "cite": tb.cite("incident", inc.incident_id, inc.title),
            "tier": t.tier,
            "tier_after_later_racks": t.tier_now,
            "decided_at": t.decided_at,
            "reasons": t.reasons,
            "owner": t.owner,
            "meaning": "a table lookup on racks and hints in the first 5 minutes, not a probability",
        }
    if tl is not None and tl.recovery is not None:
        r = tl.recovery
        out["time_to_clear"] = {
            "basis": r.basis,
            "earlier_incidents": r.earlier,
            "median_min": r.median_min,
            "middle_half_min": None if r.p25_min is None else [r.p25_min, r.p75_min],
            "long_threshold_min": RECOVERY_CFG.long_min,
            "earlier_lasting_at_least_long_threshold": r.long_earlier,
            "this_incident_lasted_min": r.actual_min,
            "earlier_examples": [
                tb.cite("incident", e.ref, "earlier incident in the basis")
                for e in r.evidence
                if e.ref != inc.incident_id
            ][:3],
            "meaning": "how long earlier incidents of this kind lasted until their alerts stopped; not a "
            "promise and not a repair time. Measured: knowing the kind did not beat ignoring it.",
        }
    if tl is not None:
        out["timeline"] = [
            {
                "at": e.ts,
                "known_live_at": e.known_at,
                "what": e.kind,
                "event": e.title,
            }
            for e in tl.events[:14]
        ]
    out["summary"] = f"{inc.incident_id}: {inc.title}"
    return out


def list_anomalies(tb: Toolbox, a: ListAnomaliesArgs) -> dict:
    counts = tb.con.execute(
        "SELECT detector, count(*) FROM anomalies WHERE dataset_id = ? GROUP BY ALL ORDER BY ALL",
        [tb.dataset_id],
    ).fetchall()
    if not counts:
        raise ToolError(f"No anomalies for {tb.dataset_id}. Run: logpulse detect {tb.dataset_id}")
    known = {d for d, _ in counts}
    if a.detector and a.detector not in known:
        raise ToolError(f"Unknown detector '{a.detector}'. Known: {', '.join(sorted(known))}")
    page = detection_read.anomalies_page(
        tb.con, tb.dataset_id, detector=a.detector, severity=a.severity, sort="score", limit=a.limit
    )
    return {
        "by_detector": {d: n for d, n in counts},
        "note": "Detectors starting with 'baseline' are comparison baselines, not findings. Scores are "
        "detector scores, not probabilities.",
        "order": "most severe, then highest score",
        "matching": page.total,
        "anomalies": [
            {
                "cite": tb.cite("anomaly", an.anomaly_id, an.title),
                "detector": an.detector,
                "title": an.title,
                "severity": an.severity.value,
                "score": an.score,
                "threshold": an.threshold,
                "start": an.start_ts,
                "detected_at": an.detected_at,
            }
            for an in page.items
        ],
        "summary": f"{len(page.items)} of {page.total} anomalies",
    }


def get_recommendations(tb: Toolbox, _: NoArgs) -> dict:
    tb.artifact(RCA_RUN, RcaRun, "logpulse rca")
    summaries = rca_read.recommendation_summaries(tb.con, tb.dataset_id)
    return {
        "note": "Grouped by playbook rule. Wording comes from a declared playbook; facts and evidence from "
        "the root-cause analysis.",
        "rules": [
            {
                "cite": tb.cite("recommendation", s.example.recommendation_id, s.title),
                "playbook_id": s.playbook_id,
                "title": s.title,
                "kind": s.kind,
                "priority": s.priority,
                "incidents": s.incidents,
                "example_incidents": [tb.cite("incident", i, f"incident {i}") for i in s.incident_ids[:5]],
                "example_actions": s.example.actions,
            }
            for s in summaries
        ],
        "summary": f"{len(summaries)} playbook rules",
    }


def get_risk(tb: Toolbox, _: NoArgs) -> dict:
    run = tb.artifact(PREDICTION_RUN, PredictionRun, "logpulse predict")
    rows = tb.con.execute(
        "SELECT payload_json FROM forecasts WHERE dataset_id = ? AND warning ORDER BY issued_at DESC LIMIT 5",
        [tb.dataset_id],
    ).fetchall()
    warnings = []
    for (payload,) in rows:
        f = Forecast.model_validate_json(payload)
        ref = f"{f.scope_id}@{f.issued_at.isoformat(timespec='seconds')}"
        warnings.append(
            {
                "cite": tb.cite("forecast", ref, f"warning for {f.scope_id} at {f.issued_at}"),
                "issued_at": f.issued_at,
                "scope": f.scope,
                "scope_id": f.scope_id,
                "risk_index": f.risk_index,
                "score": f.score,
                "top_drivers": [
                    {"feature": d.feature, "template_id": d.template_id, "value": d.value}
                    for d in f.drivers[:3]
                ],
            }
        )
    return {
        "run": {
            "cite": tb.cite("artifact", PREDICTION_RUN, "prediction run"),
            "method": run.method,
            "target": run.target_definition,
            "horizon_s": run.horizon_s,
            "forecasts": run.forecasts,
            "warnings": run.warnings,
            "target_events": run.target_events,
            "base_rate": run.base_rate,
            "notes": run.notes[:4],
        },
        "meaning": "The risk index is the percentile of a score among earlier scores (0-100). It is NOT a "
        "probability. Check get_evaluation('prediction') before saying how reliable warnings are.",
        "latest_warnings": warnings,
        "precursors": [
            {
                "cite": tb.cite("precursor", p.template_id, p.template),
                "template_id": p.template_id,
                "template": p.template,
                "quiet_hours_present": p.present,
                "followed_by_onset": p.followed,
                "relative_risk": p.relative_risk,
                "q_value": p.q_value,
            }
            for p in run.precursors[:5]
        ],
        "summary": f"{run.warnings} warnings in {run.forecasts} forecasts",
    }


def get_evaluation(tb: Toolbox, a: EvaluationArgs) -> dict:
    kind, model, command = _EVALUATIONS[a.area]
    ev = tb.artifact(kind, model, command)
    cid = tb.cite("artifact", kind, f"{a.area} evaluation against the labels")
    out: dict[str, Any] = {"cite": cid, "area": a.area, "generated_at": getattr(ev, "generated_at", None)}
    if isinstance(ev, TemplateEvaluation):
        out["results"] = [r.model_dump() for r in ev.results]
        out["notes"] = [ev.selection_note]
    elif isinstance(ev, DetectionEvaluation):
        out["protocols"] = ev.protocols
        out["scores"] = [
            {
                "protocol": s.protocol,
                "detector": s.detector,
                "segment": s.segment,
                "labelled": s.labelled,
                "precision": _rate(s.precision),
                "recall": _rate(s.recall),
                "alert_rate": _rate(s.alert_rate),
                "median_lead_s": s.median_lead_s,
            }
            for s in ev.scores[:MAX_LIST]
        ]
        out["notes"] = ev.notes
    elif isinstance(ev, CorrelationEvaluation):
        out["scores"] = [
            {
                "segment": s.segment,
                "labelled": s.labelled,
                "anomalies": s.anomalies,
                "incidents": s.incidents,
                "incident_precision": _rate(s.incident_precision),
                "positive_coverage": _rate(s.positive_coverage),
            }
            for s in ev.scores
        ]
        out["labelled_unit_to_incident"] = ev.positive_incidents
        out["notes"] = ev.notes
    elif isinstance(ev, PredictionEvaluation):
        out["scores"] = [
            {
                "method": s.method,
                "against": s.against,
                "segment": s.segment,
                "warnings": s.warnings,
                "precision": _rate(s.precision),
                "recall": _rate(s.recall),
                "base_rate": s.base_rate,
                "lift": s.lift,
                "median_lead_s": s.median_lead_s,
            }
            for s in ev.scores[:MAX_LIST]
        ]
        out["notes"] = ev.notes
    elif isinstance(ev, RcaEvaluation):
        out["scores"] = [
            {"method": s.method, "top_k": s.top_k, "incidents": s.incidents, "hits": _rate(s.hits)}
            for s in ev.scores
        ]
        out["labelled_unit_checks"] = ev.checks
        out["notes"] = ev.notes
    elif isinstance(ev, RecoveryEvaluation):
        out["scores"] = [
            {
                "method": s.method,
                "scored": s.scored,
                "actual_inside_middle_half": _rate(s.within_middle_half),
                "median_abs_error_min": s.median_abs_error_min,
                "mean_abs_error_min": s.mean_abs_error_min,
            }
            for s in ev.scores
        ]
        out["notes"] = ev.notes
    out["meaning"] = (
        "Rates are k/n with 95% Clopper-Pearson intervals. Thresholds were fixed before evaluation; "
        "nothing was tuned on the labels."
    )
    out["summary"] = f"{a.area} evaluation"
    return out


def search_templates(tb: Toolbox, a: SearchTemplatesArgs) -> dict:
    page = analytics_read.templates_page(tb.con, tb.dataset_id, q=a.text, limit=a.limit)
    return {
        "matching": page.total,
        "templates": [
            {
                "cite": tb.cite("template", t.template_id, t.template),
                "template_id": t.template_id,
                "template": t.template,
                "lines": t.event_count,
                "share_of_lines": t.share,
                "first_seen": t.first_ts,
                "last_seen": t.last_ts,
                "levels": t.levels,
            }
            for t in page.items
        ],
        "summary": f"{len(page.items)} of {page.total} templates",
    }


TOOLS: dict[str, ToolSpec] = {
    s.name: s
    for s in (
        ToolSpec(
            "dataset_summary",
            "Overview of the selected dataset: log size and span, anomalies per detector, incidents by "
            "severity, prediction and root-cause run counts. Call this first for general questions.",
            NoArgs,
            dataset_summary,
        ),
        ToolSpec(
            "list_incidents",
            "Incidents, most severe first, each with its first-ranked root-cause hypothesis. Call this "
            "for questions about what went wrong, the worst incidents, or to find incident ids.",
            ListIncidentsArgs,
            list_incidents,
        ),
        ToolSpec(
            "get_incident",
            "One incident in full: member anomalies, ranked root-cause hypotheses with support and "
            "evidence, ruled-out alternatives, recommendations, its risk tier (BGL), expected time to "
            "clear from earlier incidents, and its timeline. Call this for 'why' questions about "
            "a specific incident.",
            IncidentArgs,
            get_incident,
        ),
        ToolSpec(
            "list_anomalies",
            "Anomaly counts per detector and the most severe anomalies. Call this for questions about "
            "detections or unusual behaviour.",
            ListAnomaliesArgs,
            list_anomalies,
        ),
        ToolSpec(
            "get_recommendations",
            "Preventive and corrective recommendations grouped by playbook rule, with the incidents "
            "they apply to. Call this for 'what should we do' questions.",
            NoArgs,
            get_recommendations,
        ),
        ToolSpec(
            "get_risk",
            "Prediction method, warnings, latest warnings with drivers and precursor templates. Call "
            "this for questions about risk, forecasts or early warnings.",
            NoArgs,
            get_risk,
        ),
        ToolSpec(
            "get_evaluation",
            "Measured quality for one area (templates, detection, correlation, prediction, rca against "
            "the labels; recovery against measured incident durations), with confidence intervals. "
            "Call this before saying how reliable anything is.",
            EvaluationArgs,
            get_evaluation,
        ),
        ToolSpec(
            "search_templates",
            "Find log templates by text (e.g. 'interrupt', 'image') with line counts and first/last "
            "seen. Call this when the user mentions a specific message or component.",
            SearchTemplatesArgs,
            search_templates,
        ),
    )
}

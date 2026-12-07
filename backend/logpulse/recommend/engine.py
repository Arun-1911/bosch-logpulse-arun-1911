"""Turn ranked root-cause hypotheses into evidence-linked recommendations (pure; no database access)."""

from __future__ import annotations

from datetime import datetime

from logpulse.domain.models import EvidenceRef, Hypothesis, Recommendation, RootCauseAnalysis
from logpulse.rca.config import RcaConfig
from logpulse.recommend.playbook import RULES, Rule, matches


class _Missing:
    def __format__(self, spec: str) -> str:
        return "n/a"


class _Fields(dict):
    def __missing__(self, key: str) -> _Missing:
        return _Missing()


def _ts(t: datetime | None) -> str:
    return t.strftime("%Y-%m-%d %H:%M:%S") if t else "n/a"


def _fields(h: Hypothesis, a: RootCauseAnalysis) -> _Fields:
    m = h.metrics
    builds = [e.ref[:8] for e in h.evidence if e.kind == "session"]
    f = _Fields(
        subject=h.subject,
        detail=h.detail,
        component=h.component or "unknown component",
        location=h.location or "the nodes that logged it",
        first_seen=_ts(h.first_seen),
        window=f"{_ts(a.start_ts)} to {_ts(a.end_ts)}",
        builds=", ".join(builds) if builds else "the affected builds",
    )
    f.update({k: v for k, v in m.items()})
    if "count" in m:
        f["count"] = int(m["count"])
    if "concurrent" in m:
        f["concurrent"] = int(m["concurrent"])
    if "observed_s_min" in m and "observed_s_max" in m:
        lo, hi = m["observed_s_min"], m["observed_s_max"]
        f["observed_s"] = f"{hi:.1f} s" if lo == hi else f"{lo:.1f}-{hi:.1f} s"
    return f


def _family(rule: Rule) -> str:
    return rule.playbook_id.rsplit("-", 1)[0]


def rules_for(h: Hypothesis, dataset_id: str) -> list[Rule]:
    """All rules of the first matching family; the generic rule only when nothing specific matches."""
    fields = (h.subject, h.detail, h.component or "")
    hits = [r for r in RULES if matches(r, dataset_id, h.kind, fields)]
    specific = [r for r in hits if not r.playbook_id.startswith("GEN-")]
    if specific:
        fam = _family(specific[0])
        return [r for r in specific if _family(r) == fam]
    return hits[:1]


def _priority(rule: Rule, h: Hypothesis, a: RootCauseAnalysis) -> str:
    if h.kind == "collection_gap":
        return "high"
    if h.support == "strong" and a.severity in ("critical", "high") and rule.kind != "investigation":
        return "high"
    if h.support in ("strong", "moderate"):
        return "medium"
    return "low"


def recommend(a: RootCauseAnalysis, cfg: RcaConfig) -> list[Recommendation]:
    out: list[Recommendation] = []
    seen: set[str] = set()
    for h in a.hypotheses[: cfg.recommendations_per_incident]:
        fields = _fields(h, a)
        for rule in rules_for(h, a.dataset_id):
            if rule.playbook_id in seen:
                continue
            seen.add(rule.playbook_id)
            out.append(
                Recommendation(
                    recommendation_id=f"{a.incident_id}/R{len(out) + 1}",
                    dataset_id=a.dataset_id,
                    kind=rule.kind,
                    title=rule.title,
                    rationale=rule.rationale,
                    actions=[act.format_map(fields) for act in rule.actions],
                    triggered_by=[
                        EvidenceRef(kind="incident", ref=a.incident_id, note=a.title),
                        *h.evidence,
                    ],
                    incident_id=a.incident_id,
                    hypothesis_id=h.hypothesis_id,
                    playbook_id=rule.playbook_id,
                    priority=_priority(rule, h, a),
                    matched_on=f"hypothesis {h.rank}: {h.statement}",
                )
            )
    return out

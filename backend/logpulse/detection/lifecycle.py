"""OpenStack VM lifecycles and the detectors that score them.

A lifecycle is every event carrying one ``[instance: <uuid>]`` session id. Build milestones are
recognised from message text; durations between them are *derived* values.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import duckdb

from logpulse.detection.config import DetectionConfig
from logpulse.detection.robust import ExpandingBaseline, RobustThreshold, StaticBaseline
from logpulse.storage import db

MILESTONES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("claim_start", re.compile(r"Attempting claim")),
    ("claim_done", re.compile(r"Claim successful")),
    ("image", re.compile(r"Creating image")),
    ("vm_started", re.compile(r"VM Started \(Lifecycle Event\)")),
    ("spawned", re.compile(r"Instance spawned successfully")),
    ("built", re.compile(r"Took [\d.]+ seconds to build instance")),
)
# Build phases scored for early warning. The final "built" line is never a phase end, so the
# outcome it reports cannot leak into an early-warning decision.
PHASES: tuple[tuple[str, str, str], ...] = (
    ("claim", "claim_start", "claim_done"),
    ("prepare", "claim_done", "image"),
    ("boot", "image", "vm_started"),
    ("spawn", "vm_started", "spawned"),
)
BUILD_SECONDS = re.compile(r"Took ([\d.]+) seconds to build instance")


@dataclass
class Lifecycle:
    instance: str
    segment: str
    start_ts: datetime
    first_seq: int
    milestones: dict[str, tuple[datetime, int]] = field(default_factory=dict)
    build_s: float | None = None  # derived from "Took N seconds to build instance"
    events: list[tuple[int, datetime, str | None, str | None]] = field(
        default_factory=list
    )  # seq, ts, tpl, level

    @property
    def end_ts(self) -> datetime | None:
        """Build completion: the time the 'built' line was logged."""
        m = self.milestones.get("built")
        return m[0] if m else None

    def phase(self, name: str) -> tuple[datetime | None, datetime | None]:
        _, a, b = next(p for p in PHASES if p[0] == name)
        start = self.milestones.get(a)
        end = self.milestones.get(b)
        return (start[0] if start else None, end[0] if end else None)


def load_lifecycles(con: duckdb.DuckDBPyConnection, dataset_id: str) -> tuple[list[Lifecycle], datetime]:
    """Lifecycles containing a build ('Attempting claim'), in start order, plus the last dataset timestamp."""
    df = db.frame(
        con,
        """SELECT e.event_seq, e.ts, e.session_id, e.source_file, e.message, e.level, t.template_id
           FROM events e LEFT JOIN event_templates t USING (dataset_id, event_seq)
           WHERE e.dataset_id = ? AND e.session_id IS NOT NULL AND e.ts IS NOT NULL
           ORDER BY e.event_seq""",
        [dataset_id],
    )
    last_ts = db.first(con.execute("SELECT max(ts) FROM events WHERE dataset_id = ?", [dataset_id]))[0]
    by_id: dict[str, Lifecycle] = {}
    for seq, ts, sid, src, msg, level, tpl in df.iter_rows():
        lc = by_id.get(sid)
        if lc is None:
            lc = by_id[sid] = Lifecycle(instance=sid, segment=src, start_ts=ts, first_seq=seq)
        lc.events.append((seq, ts, tpl, level))
        text = msg or ""
        for name, rx in MILESTONES:
            if name not in lc.milestones and rx.search(text):
                lc.milestones[name] = (ts, seq)
                if name == "claim_start":
                    lc.segment, lc.start_ts = src, ts
                if name == "built" and (m := BUILD_SECONDS.search(text)):
                    lc.build_s = float(m.group(1))
    builds = [lc for lc in by_id.values() if "claim_start" in lc.milestones]
    builds.sort(key=lambda lc: lc.milestones["claim_start"][0])
    return builds, last_ts


def warmup_end(lifecycles: list[Lifecycle], n: int) -> datetime | None:
    """Time the n-th build completed; nothing starting before it is scored under protocol P1."""
    ends = sorted(lc.end_ts for lc in lifecycles if lc.end_ts is not None)
    return ends[n - 1] if len(ends) >= n else None


@dataclass(frozen=True)
class LifecycleAlert:
    detector: str
    instance: str
    alert_ts: datetime  # when the detector would have fired, using only earlier data
    score: float
    lead_s: float | None  # seconds between the alert and build completion (positive = early)
    metrics: dict[str, float]
    evidence_seqs: tuple[int, ...]
    reason: str


Baseline = ExpandingBaseline | StaticBaseline
BaselineFactory = Callable[[list[tuple[datetime, float]]], Baseline]


def expanding(cfg: DetectionConfig) -> BaselineFactory:
    return lambda items: ExpandingBaseline(items, cfg.robust_z, cfg.scale_rel_floor, cfg.scale_abs_floor_s)


def static(cfg: DetectionConfig) -> BaselineFactory:
    return lambda items: StaticBaseline(
        [v for _, v in items], cfg.robust_z, cfg.scale_rel_floor, cfg.scale_abs_floor_s
    )


def _lead(lc: Lifecycle, alert_ts: datetime) -> float | None:
    return (lc.end_ts - alert_ts).total_seconds() if lc.end_ts else None


def phase_timing(
    scored: Iterable[Lifecycle], reference: Iterable[Lifecycle], factory: BaselineFactory, last_ts: datetime
) -> list[LifecycleAlert]:
    """Early warning: fire when a build phase has run longer than its threshold without finishing.

    The threshold for a phase starting at s comes from phases of reference lifecycles that finished
    before s. The alert time is s + threshold, so it never depends on when (or whether) the phase ends.
    """
    scored = list(scored)
    alerts: dict[str, LifecycleAlert] = {}
    for name, a, b in PHASES:
        items = []
        for lc in reference:
            s, e = lc.phase(name)
            if s and e:
                items.append((e, (e - s).total_seconds()))
        baseline = factory(items)
        for lc in sorted(scored, key=lambda x: x.phase(name)[0] or datetime.max):
            s, e = lc.phase(name)
            if s is None:
                continue
            th: RobustThreshold | None = baseline.threshold_before(s)
            if th is None:
                continue
            observed = (e - s).total_seconds() if e else (last_ts - s).total_seconds()
            if observed <= th.threshold:
                continue
            alert_ts = s + timedelta(seconds=th.threshold)
            prev = alerts.get(lc.instance)
            if prev is not None and prev.alert_ts <= alert_ts:
                continue
            seqs = [lc.milestones[a][1]] + ([lc.milestones[b][1]] if b in lc.milestones else [])
            alerts[lc.instance] = LifecycleAlert(
                detector="lifecycle_phase_timing",
                instance=lc.instance,
                alert_ts=alert_ts,
                score=round(th.z(observed), 3),
                lead_s=_lead(lc, alert_ts),
                metrics={
                    f"{name}_observed_s": round(observed, 3),
                    f"{name}_baseline_median_s": round(th.median, 3),
                    f"{name}_threshold_s": round(th.threshold, 3),
                    "baseline_n": th.n,
                },
                evidence_seqs=tuple(seqs),
                reason=(
                    f"'{name}' phase took {observed:.2f}s{'' if e else ' (not finished)'}; threshold "
                    f"{th.threshold:.2f}s from {th.n} earlier phases (median {th.median:.2f}s)"
                ),
            )
    return list(alerts.values())


def outcome_timing(
    scored: Iterable[Lifecycle], reference: Iterable[Lifecycle], factory: BaselineFactory
) -> list[LifecycleAlert]:
    """Detection at completion from the derived build time ("Took N seconds to build instance")."""
    items = [(lc.end_ts, lc.build_s) for lc in reference if lc.end_ts and lc.build_s is not None]
    baseline = factory(items)
    out = []
    for lc in sorted((x for x in scored if x.end_ts and x.build_s is not None), key=lambda x: x.end_ts):
        th = baseline.threshold_before(lc.end_ts)
        if th is None or lc.build_s <= th.threshold:
            continue
        out.append(
            LifecycleAlert(
                detector="lifecycle_outcome_timing",
                instance=lc.instance,
                alert_ts=lc.end_ts,
                score=round(th.z(lc.build_s), 3),
                lead_s=0.0,
                metrics={
                    "build_s": lc.build_s,
                    "baseline_median_s": round(th.median, 3),
                    "threshold_s": round(th.threshold, 3),
                    "baseline_n": th.n,
                },
                evidence_seqs=(lc.milestones["built"][1],),
                reason=(
                    f"build took {lc.build_s:.2f}s (derived); threshold {th.threshold:.2f}s "
                    f"from {th.n} earlier builds"
                ),
            )
        )
    return out


def _transitions(lc: Lifecycle) -> list[tuple[tuple[str, str], datetime, int]]:
    ev = [e for e in lc.events if e[2] is not None]
    return [((a[2], b[2]), b[1], b[0]) for a, b in zip(ev, ev[1:], strict=False)]  # type: ignore[misc]


def sequence_novelty(
    scored: Iterable[Lifecycle], reference: Iterable[Lifecycle], causal: bool
) -> list[LifecycleAlert]:
    """Flag lifecycles containing a template transition never seen in reference lifecycles.

    Causal mode: a transition counts as seen at time t if any reference lifecycle logged it before t.
    """
    first_seen: dict[tuple[str, str], datetime] = {}
    for lc in reference:
        for key, ts, _ in _transitions(lc):
            if key not in first_seen or ts < first_seen[key]:
                first_seen[key] = ts
    out = []
    for lc in scored:
        novel = [
            (key, ts, seq)
            for key, ts, seq in _transitions(lc)
            if key not in first_seen or (causal and first_seen[key] >= ts)
        ]
        if not novel:
            continue
        alert_ts = novel[0][1]
        out.append(
            LifecycleAlert(
                detector="lifecycle_sequence",
                instance=lc.instance,
                alert_ts=alert_ts,
                score=float(len(novel)),
                lead_s=_lead(lc, alert_ts),
                metrics={"novel_transitions": len(novel), "transitions": len(_transitions(lc))},
                evidence_seqs=tuple(seq for _, _, seq in novel[:10]),
                reason="unseen template transitions: " + ", ".join(f"{a}->{b}" for (a, b), _, _ in novel[:5]),
            )
        )
    return out


def error_level(scored: Iterable[Lifecycle]) -> list[LifecycleAlert]:
    """Baseline: a lifecycle with any ERROR or CRITICAL line."""
    out = []
    for lc in scored:
        bad = [(seq, ts) for seq, ts, _, level in lc.events if level in ("ERROR", "CRITICAL")]
        if bad:
            out.append(
                LifecycleAlert(
                    detector="baseline_error_level",
                    instance=lc.instance,
                    alert_ts=bad[0][1],
                    score=float(len(bad)),
                    lead_s=_lead(lc, bad[0][1]),
                    metrics={"error_lines": len(bad)},
                    evidence_seqs=tuple(s for s, _ in bad[:10]),
                    reason=f"{len(bad)} ERROR/CRITICAL lines",
                )
            )
    return out

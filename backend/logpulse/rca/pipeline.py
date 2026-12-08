"""Root-cause analysis for every stored incident, plus the recommendations that follow from it.

Reads incidents, anomalies, events and template windows; never reads labels.
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import duckdb
import polars as pl

from logpulse.config import Settings
from logpulse.correlation.context import location_of
from logpulse.correlation.pipeline import ARTIFACT as CORRELATION_RUN
from logpulse.detection import lifecycle as lc_mod
from logpulse.detection.config import DEFAULT as DETECTION
from logpulse.detection.lifecycle import Lifecycle
from logpulse.detection.windows import WindowMatrix, load_windows
from logpulse.domain.models import (
    Anomaly,
    CorrelationRun,
    DetectionRun,
    EvidenceRef,
    Hypothesis,
    Incident,
    RcaRun,
    Recommendation,
    RootCauseAnalysis,
)
from logpulse.rca import categories as cat
from logpulse.rca import engine
from logpulse.rca.config import DEFAULT, NOTES, PHASE_SPANS, RcaConfig
from logpulse.recommend.engine import recommend
from logpulse.recommend.playbook import PLAYBOOK_HASH
from logpulse.recovery.pipeline import ARTIFACT as RECOVERY
from logpulse.recovery.pipeline import estimate_recovery
from logpulse.storage import db

ARTIFACT = "rca_run"
CAVEAT = (
    "Hypotheses are associations in the logs around the incident, ranked by how unusual they are compared "
    "with earlier data. They say where to look first; they do not prove a cause."
)
METHOD = (
    "For each incident, candidate explanations are tested against data from before it: templates logged "
    "more often than their earlier rate (or for the first time) in the incident's analysis bins; for "
    "OpenStack builds, each build phase against the detector's causal threshold, the number of overlapping "
    "builds against earlier builds, unseen lifecycle paths, and silences in log collection. Supported "
    "hypotheses are ranked by -log10 of their (approximate, multiple-testing adjusted) tail probability, "
    "with collection gaps first because they invalidate timing evidence. Recommendations come from a "
    "declared playbook and cite the hypothesis they act on."
)


def _incidents(con: duckdb.DuckDBPyConnection, dataset_id: str) -> list[Incident]:
    rows = con.execute(
        "SELECT payload_json FROM incidents WHERE dataset_id = ? ORDER BY incident_id", [dataset_id]
    ).fetchall()
    return [Incident.model_validate_json(r[0]) for r in rows]


class _Context:
    """Everything an incident analysis needs, loaded once per dataset."""

    def __init__(self, con: duckdb.DuckDBPyConnection, dataset_id: str, cfg: RcaConfig) -> None:
        self.con, self.dataset_id, self.cfg = con, dataset_id, cfg
        self.anomalies = {
            r[0]: Anomaly.model_validate_json(r[1])
            for r in con.execute(
                "SELECT anomaly_id, payload_json FROM anomalies WHERE dataset_id = ?", [dataset_id]
            ).fetchall()
        }
        self.texts = dict(
            con.execute(
                "SELECT template_id, template FROM templates WHERE dataset_id = ?", [dataset_id]
            ).fetchall()
        )
        self.win: WindowMatrix = load_windows(con, dataset_id)
        det = db.get_artifact(con, dataset_id, "detection_run", DetectionRun)
        self.rack = det is not None and "rack_harmless" in det.config  # the per-rack detector ran
        self.harmless: list[str] = det.config["rack_harmless"] if self.rack else []
        self.lifecycles: list[Lifecycle] = []
        self.by_instance: dict[str, Lifecycle] = {}
        self.phase_tests: dict[str, list[engine.PhaseTest]] = defaultdict(list)
        self.conc: dict[str, int] = {}
        if dataset_id == "openstack":
            self.lifecycles, last_ts = lc_mod.load_lifecycles(con, dataset_id)
            self.by_instance = {lc.instance: lc for lc in self.lifecycles}
            units = {a.unit_id for a in self.anomalies.values() if a.unit_type == "session"}
            for t in engine.phase_tests(self.lifecycles, units, lc_mod.expanding(DETECTION), last_ts):
                self.phase_tests[t.instance].append(t)
            self.conc = engine.concurrency(self.lifecycles)


# --- template hypotheses (both datasets) ---------------------------------------------------------------


def _template_hypotheses(
    ctx: _Context, inc: Incident, next_id: Callable[[], str]
) -> tuple[list[Hypothesis], int, int, list[str]]:
    cfg, w = ctx.cfg, ctx.win
    span = engine.window_bins(w.bins, w.bin_seconds, inc.start_ts, inc.end_ts)
    if span is None:
        return [], 0, 0, ["The incident falls outside the analysis bins, so templates were not tested."]
    lo, hi = span
    if lo < cfg.min_history_bins:
        return [], 0, lo, [f"Only {lo} analysis bins precede the incident, so templates were not tested."]
    tests, n_tested = engine.template_tests(w.counts, w.templates, lo, hi, cfg)
    t0, t1 = w.bins[lo], w.bins[hi] + timedelta(seconds=w.bin_seconds)
    out = []
    if n_tested and not tests:
        out.append(
            Hypothesis(
                hypothesis_id=next_id(),
                rank=None,
                kind="unusual_template",
                statement=(
                    f"None of the {n_tested} templates with at least {cfg.min_count} lines in the "
                    "incident window "
                    "was unusual compared with earlier bins"
                ),
                subject="all templates",
                support="not_supported",
                p_value=None,
                score=None,
                metrics={"templates_tested": float(n_tested), "history_bins": float(lo)},
                evidence=[
                    EvidenceRef(
                        kind="metric",
                        ref="templates_tested",
                        note=f"{n_tested} templates, {t0:%Y-%m-%d %H:%M} to {t1:%Y-%m-%d %H:%M}",
                    )
                ],
            )
        )
    for t in tests[: cfg.max_hypotheses]:
        out.append(_template_hypothesis(ctx, t, t0, t1, next_id()))
    caveats = []
    if len(tests) > cfg.max_hypotheses:
        caveats.append(f"{len(tests) - cfg.max_hypotheses} further unusual templates are not listed.")
    return out, n_tested, lo, caveats


def _template_hypothesis(
    ctx: _Context, t: engine.TemplateTest, t0: datetime, t1: datetime, hid: str
) -> Hypothesis:
    cfg = ctx.cfg
    rows = ctx.con.execute(
        """SELECT e.host, e.component, count(*) AS n,
                  count(*) FILTER (WHERE e.level IN ('ERROR', 'CRITICAL')) AS severe, min(e.ts) AS first
           FROM events e JOIN event_templates x USING (dataset_id, event_seq)
           WHERE e.dataset_id = ? AND x.template_id = ? AND e.ts >= ? AND e.ts < ?
           GROUP BY ALL""",
        [ctx.dataset_id, t.template_id, t0, t1],
    ).fetchall()
    examples = ctx.con.execute(
        """SELECT e.event_seq, e.ts, e.message
           FROM events e JOIN event_templates x USING (dataset_id, event_seq)
           WHERE e.dataset_id = ? AND x.template_id = ? AND e.ts >= ? AND e.ts < ?
           ORDER BY e.ts, e.event_seq LIMIT ?""",
        [ctx.dataset_id, t.template_id, t0, t1, cfg.example_events],
    ).fetchall()
    total = sum(r[2] for r in rows) or 1
    severe = sum(r[3] for r in rows)
    first = min((r[4] for r in rows), default=None)
    comp = Counter()
    places = Counter()
    hosts = Counter()
    for host, component, n, _, _ in rows:
        comp[component or "unknown"] += n
        hosts[host] += n
        places[location_of(host, cfg.location_parts)] += n
    component = comp.most_common(1)[0][0] if comp else None
    location = None
    where = ""
    top_place, top_n = places.most_common(1)[0] if places else (None, 0)
    if top_place and top_n / total >= cfg.localised_share:
        top_host, host_n = hosts.most_common(1)[0]
        location = top_host if host_n == total and top_host else top_place
        where = f"; {top_n / total:.0%} of its lines on {location}"
    text = ctx.texts.get(t.template_id, "")
    short = text if len(text) <= 120 else text[:117] + "..."
    if t.new:
        kind = "new_template"
        statement = f"New template {t.template_id} appeared {t.count} times ({component}){where}"
    else:
        kind = "unusual_template"
        ratio = t.count / t.expected if t.expected else float("inf")
        statement = (
            f"{t.template_id} logged {t.count} lines against {t.expected:.1f} expected from earlier bins "
            f"({ratio:.0f}x, {component}){where}"
        )
    return Hypothesis(
        hypothesis_id=hid,
        rank=None,
        kind=kind,
        statement=statement,
        subject=t.template_id,
        detail=short,
        component=component,
        location=location,
        support=engine.support_of(t.p_adj, t.count, cfg),
        p_value=float(f"{max(t.p_adj, engine.P_FLOOR):.3g}"),
        score=engine.score_of(t.p_adj),
        first_seen=first,
        metrics={
            "count": float(t.count),
            "expected": t.expected,
            "severe_share": round(severe / total, 3),
            "p_raw": float(f"{t.p:.3g}"),
        },
        evidence=[EvidenceRef(kind="template", ref=t.template_id, note=short)]
        + [
            EvidenceRef(kind="event", ref=str(seq), note=f"{ts:%Y-%m-%d %H:%M:%S} {(msg or '')[:120]}")
            for seq, ts, msg in examples
        ]
        + [EvidenceRef(kind="metric", ref="count_vs_expected", note=f"{t.count} vs {t.expected:.1f}")],
    )


# --- BGL rack incidents: first failure (Meghna Mandawra's Agent 5 rule) ----------------------------------


def _first_failure_hypothesis(ctx: _Context, inc: Incident, next_id: Callable[[], str]) -> list[Hypothesis]:
    """The message family of the incident's earliest cause among its biggest suspicious-line threads."""
    racks = sorted(inc.components)
    rows = ctx.con.execute(
        """SELECT x.template_id, count(*) AS n,
                  count(DISTINCT regexp_extract(e.host, '^(R[0-9A-Z]{2})', 1)) AS racks,
                  min(e.ts) AS first, arg_min(e.event_seq, (e.ts, e.event_seq)) AS first_seq
           FROM events e JOIN event_templates x USING (dataset_id, event_seq)
           WHERE e.dataset_id = 'bgl' AND e.ts >= ? AND e.ts < ? AND e.level IN ('ERROR', 'CRITICAL')
             AND regexp_extract(e.host, '^(R[0-9A-Z]{2})', 1) IN (SELECT unnest(?::VARCHAR[]))
             AND x.template_id NOT IN (SELECT unnest(?::VARCHAR[]))
           GROUP BY 1""",
        [inc.start_ts, inc.end_ts, racks, ctx.harmless or [""]],
    ).fetchall()
    threads = [cat.Thread(t, ctx.texts.get(t, ""), n, r, f, s) for t, n, r, f, s in rows]
    found = cat.first_failure(threads, ctx.cfg.bgl_threads)
    if found is None:
        return []
    fam, main = found
    lead = main[0]
    lines = sum(t.lines for t in main)
    text = lead.text if len(lead.text) <= 120 else lead.text[:117] + "..."
    known = fam.id in cat.CAUSES
    return [
        Hypothesis(
            hypothesis_id=next_id(),
            rank=None,
            kind="first_failure",
            statement=(
                f"{fam.title}: {fam.means}. Earliest such line {lead.first:%Y-%m-%d %H:%M:%S} "
                f"({lead.template_id}); {lines} lines on {max(t.racks for t in main)} rack(s); "
                f"owner: {fam.owner}"
            ),
            subject=lead.template_id,
            detail=text,
            component=fam.id,
            location=", ".join(racks[:4]) + (" …" if len(racks) > 4 else ""),
            support="moderate" if known else "weak",
            p_value=None,
            score=None,
            first_seen=lead.first,
            metrics={"count": float(lines), "threads": float(len(main)), "racks": float(len(racks))},
            evidence=[EvidenceRef(kind="template", ref=t.template_id, note=t.text[:120]) for t in main]
            + [
                EvidenceRef(kind="event", ref=str(t.first_seq), note=f"first line of {t.template_id}")
                for t in main
            ],
            caveat="Family from a declared table of BGL message meanings (Meghna Mandawra's Agent 5), "
            "not a statistical test; support says only whether a known cause family matched.",
        )
    ]


# --- OpenStack build hypotheses ---------------------------------------------------------------------


def _phase_hypotheses(
    ctx: _Context, builds: list[str], inc: Incident, next_id: Callable[[], str]
) -> list[Hypothesis]:
    cfg = ctx.cfg
    tests = [t for b in builds for t in ctx.phase_tests.get(b, [])]
    if not tests:
        return []
    n_tests = len(tests)
    by_phase: dict[str, list[engine.PhaseTest]] = defaultdict(list)
    for t in tests:
        by_phase[t.phase].append(t)
    phase_anoms = {
        a.unit_id: a.anomaly_id
        for a in (ctx.anomalies[x] for x in inc.anomaly_ids)
        if a.detector == "lifecycle_phase_timing"
    }
    out = []
    for phase, ts in by_phase.items():
        component, span = PHASE_SPANS[phase]
        over_all = [t for t in ts if t.over]
        gaps = _gap_hypotheses(ctx, over_all, next_id)
        out.extend(gaps)
        gapped = {h.subject for h in gaps}  # timing spans missing data: not evidence of a slow phase
        over = [t for t in over_all if t.instance not in gapped]
        if over:
            p = max(min(1.0, min(t.p for t in over) * n_tests), engine.P_FLOOR)
            obs = [t.observed_s for t in over]
            first = min(t.start + timedelta(seconds=t.threshold_s) for t in over)
            evidence: list[EvidenceRef] = []
            for t in over:
                if t.instance in phase_anoms:
                    evidence.append(
                        EvidenceRef(kind="anomaly", ref=phase_anoms[t.instance], note="phase-timing alert")
                    )
                evidence.append(
                    EvidenceRef(
                        kind="session",
                        ref=t.instance,
                        note=f"{phase} took {t.observed_s:.1f} s (z {t.z:.1f})",
                    )
                )
                lc = ctx.by_instance.get(t.instance)
                if lc:
                    _, a_ms, b_ms = next(x for x in lc_mod.PHASES if x[0] == phase)
                    for ms in (a_ms, b_ms):
                        if ms in lc.milestones:
                            evidence.append(
                                EvidenceRef(kind="event", ref=str(lc.milestones[ms][1]), note=f"'{ms}' line")
                            )
            observed = f"{max(obs):.1f} s" if len(obs) == 1 else f"{min(obs):.1f}-{max(obs):.1f} s"
            out.append(
                Hypothesis(
                    hypothesis_id=next_id(),
                    rank=None,
                    kind="phase_delay",
                    statement=(
                        f"The {phase} phase overran in {len(over)} of {len(ts)} builds: {observed} against a "
                        f"typical {over[0].median_s:.1f} s (threshold {over[0].threshold_s:.1f} s, "
                        "robust z up "
                        f"to {max(t.z for t in over):.1f})"
                    ),
                    subject=phase,
                    detail=span,
                    component=component,
                    support=engine.support_of(p, None, cfg),
                    p_value=float(f"{p:.3g}"),
                    score=engine.score_of(p),
                    first_seen=first,
                    metrics={
                        "n_builds": float(len(over)),
                        "observed_s_min": min(obs),
                        "observed_s_max": max(obs),
                        "median_s": over[0].median_s,
                        "threshold_s": over[0].threshold_s,
                        "z_max": max(t.z for t in over),
                        "baseline_n": float(over[0].baseline_n),
                    },
                    evidence=evidence,
                    caveat=(
                        "Normal-tail p from a robust z is an approximation; it ranks, it is not calibrated."
                    ),
                )
            )
        else:
            zmax = max(t.z for t in ts)
            statement = (
                f"The {phase} phase overran only where its timing spans a collection gap, so no delay "
                "is claimed"
                if over_all
                else f"The {phase} phase stayed within its threshold in all {len(ts)} builds (z at "
                f"most {zmax:.1f})"
            )
            out.append(
                Hypothesis(
                    hypothesis_id=next_id(),
                    rank=None,
                    kind="phase_delay",
                    statement=statement,
                    subject=phase,
                    detail=span,
                    component=component,
                    support="not_supported",
                    p_value=None,
                    score=None,
                    metrics={"z_max": zmax, "threshold_s": ts[0].threshold_s},
                    evidence=[
                        EvidenceRef(kind="session", ref=t.instance, note=f"{phase} took {t.observed_s:.1f} s")
                        for t in ts
                    ],
                )
            )
    return out


def _gap_hypotheses(
    ctx: _Context, over: list[engine.PhaseTest], next_id: Callable[[], str]
) -> list[Hypothesis]:
    out = []
    for t in over:
        end = t.end or (t.start + timedelta(seconds=t.observed_s))
        row = db.first(
            ctx.con.execute(
                """WITH s AS (
                     SELECT event_seq, ts, lead(event_seq) OVER w AS nseq, lead(ts) OVER w AS nts
                     FROM events WHERE dataset_id = ? AND ts >= ? AND ts <= ?
                     WINDOW w AS (ORDER BY ts, event_seq))
                   SELECT event_seq, ts, nseq, nts, epoch(nts) - epoch(ts) AS g FROM s
                   WHERE nts IS NOT NULL ORDER BY g DESC LIMIT 1""",
                [ctx.dataset_id, t.start, end],
            )
        )
        if not row or row[4] < ctx.cfg.gap_s:
            continue
        a_seq, a_ts, b_seq, b_ts, gap = row
        out.append(
            Hypothesis(
                hypothesis_id=next_id(),
                rank=None,
                kind="collection_gap",
                statement=(
                    f"No service logged anything for {gap / 3600:.1f} h inside the slow {t.phase} phase of "
                    f"{t.instance[:8]}: the delay is most likely missing data, not a slow build"
                ),
                subject=t.instance,
                detail=f"{a_ts:%Y-%m-%d %H:%M:%S} to {b_ts:%Y-%m-%d %H:%M:%S}",
                support="strong",
                p_value=None,
                score=None,
                first_seen=a_ts,
                metrics={"gap_s": round(gap, 1)},
                evidence=[
                    EvidenceRef(kind="session", ref=t.instance, note=f"{t.phase} took {t.observed_s:.0f} s"),
                    EvidenceRef(kind="event", ref=str(a_seq), note="last line before the silence"),
                    EvidenceRef(kind="event", ref=str(b_seq), note="first line after it"),
                ],
            )
        )
    return out


def _contention_hypothesis(ctx: _Context, builds: list[str], next_id: Callable[[], str]) -> list[Hypothesis]:
    tests = [c for b in builds if (c := engine.contention_test(ctx.lifecycles, ctx.conc, b))]
    if not tests:
        return []
    worst = min(tests, key=lambda c: c.p)
    p = min(1.0, worst.p * len(tests))
    support = engine.support_of(p, None, ctx.cfg)
    share = worst.p * 100
    verdict = "more than" if support != "not_supported" else "not unusual:"
    return [
        Hypothesis(
            hypothesis_id=next_id(),
            rank=None,
            kind="contention",
            statement=(
                f"{worst.concurrent} other builds overlapped {worst.instance[:8]}, {verdict} the typical "
                f"{worst.baseline_median:.0f} ({share:.0f}% of {worst.baseline_n} earlier builds had as many)"
            ),
            subject=worst.instance[:8],
            detail="builds overlapping in time on the single compute host",
            component="nova-compute",
            support=support,
            p_value=float(f"{p:.3g}"),
            score=engine.score_of(p) if support != "not_supported" else None,
            metrics={
                "concurrent": float(worst.concurrent),
                "baseline_median": worst.baseline_median,
                "baseline_n": float(worst.baseline_n),
            },
            evidence=[
                EvidenceRef(kind="session", ref=c.instance, note=f"{c.concurrent} overlapping builds")
                for c in tests
            ],
        )
    ]


def _sequence_hypotheses(ctx: _Context, inc: Incident, next_id: Callable[[], str]) -> list[Hypothesis]:
    out = []
    for a in (ctx.anomalies[x] for x in inc.anomaly_ids):
        if a.detector != "lifecycle_sequence":
            continue
        lc = ctx.by_instance.get(a.unit_id)
        earlier = sum(x.start_ts < lc.start_ts for x in ctx.lifecycles) if lc else 0
        p = 1.0 / (earlier + 1)
        out.append(
            Hypothesis(
                hypothesis_id=next_id(),
                rank=None,
                kind="sequence_deviation",
                statement=f"Build {a.unit_id[:8]} took a path no earlier build ({earlier}) took: {a.summary}",
                subject=a.unit_id[:8],
                detail=a.summary,
                component=a.component or a.service,
                support=engine.support_of(p, None, ctx.cfg),
                p_value=float(f"{p:.3g}"),
                score=engine.score_of(p),
                first_seen=a.detected_at,
                metrics={"earlier_builds": float(earlier)},
                evidence=[EvidenceRef(kind="anomaly", ref=a.anomaly_id, note=a.title), *a.evidence[:4]],
            )
        )
    return out


# --- assembly -------------------------------------------------------------------------------------------


def analyse_incident(ctx: _Context, inc: Incident) -> RootCauseAnalysis:
    counter = iter(range(1, 10_000))

    def next_id() -> str:
        return f"{inc.incident_id}/H{next(counter)}"

    hyps, n_tested, history, caveats = _template_hypotheses(ctx, inc, next_id)
    if (
        ctx.dataset_id == "bgl"
        and ctx.rack
        and any(ctx.anomalies[a].unit_type == "rack_window" for a in inc.anomaly_ids if a in ctx.anomalies)
    ):
        hyps += _first_failure_hypothesis(ctx, inc, next_id)
    if ctx.dataset_id == "openstack":
        builds = sorted(
            {ctx.anomalies[a].unit_id for a in inc.anomaly_ids if ctx.anomalies[a].unit_type == "session"}
        )
        hyps += _phase_hypotheses(ctx, builds, inc, next_id)
        hyps += _contention_hypothesis(ctx, builds, next_id)
        hyps += _sequence_hypotheses(ctx, inc, next_id)
        caveats.append(
            "The fault injected into the labelled OpenStack builds is not documented, so no "
            "hypothesis can be "
            "checked against a known cause."
        )
    ranked, considered = engine.rank(hyps, ctx.cfg)
    explained = any(h.support in ("strong", "moderate") for h in ranked)
    if ranked:
        top = ranked[0]
        summary = f"First place to look: {top.statement} ({top.support} support)."
    else:
        summary = "Nothing beyond the detected anomaly is supported by the logs; the incident is unexplained."
    return RootCauseAnalysis(
        incident_id=inc.incident_id,
        dataset_id=inc.dataset_id,
        start_ts=inc.start_ts,
        end_ts=inc.end_ts,
        severity=inc.severity,
        title=inc.title,
        summary=summary,
        explained=explained,
        hypotheses=ranked,
        considered=considered,
        templates_tested=n_tested,
        baseline_bins=history,
        caveats=[CAVEAT, *caveats],
    )


def analyse_dataset(dataset_id: str, settings: Settings, cfg: RcaConfig = DEFAULT) -> RcaRun:
    started = time.perf_counter()
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        corr = db.get_artifact(con, dataset_id, CORRELATION_RUN, CorrelationRun)
        if corr is None:
            raise LookupError(f"No incidents for '{dataset_id}'. Run: logpulse correlate {dataset_id}")
        ctx = _Context(con, dataset_id, cfg)
        incidents = _incidents(con, dataset_id)
        analyses = [analyse_incident(ctx, inc) for inc in incidents]
        recs: list[Recommendation] = [r for a in analyses for r in recommend(a, cfg)]
        _write(con, dataset_id, analyses, recs)
        run = RcaRun(
            dataset_id=dataset_id,
            generated_at=datetime.now(UTC),
            config_hash=cfg.config_hash,
            config=cfg.as_dict(),
            playbook_hash=PLAYBOOK_HASH,
            correlation_config_hash=corr.config_hash,
            method=METHOD,
            incidents=len(analyses),
            explained=sum(a.explained for a in analyses),
            top_kinds=dict(Counter(a.hypotheses[0].kind for a in analyses if a.hypotheses).most_common()),
            recommendations=len(recs),
            playbook_hits=dict(Counter(r.playbook_id for r in recs).most_common()),
            notes=[
                NOTES["p_value"],
                NOTES["support"],
                NOTES["collection_gap"],
                "Recommendation wording comes from a declared playbook (operations guidance written for "
                "LogPulse, matched by hypothesis kind and keywords in the template text); the facts and "
                "evidence in each recommendation come from the analysis.",
            ],
            duration_s=round(time.perf_counter() - started, 2),
        )
        db.put_artifact(con, dataset_id, ARTIFACT, run)
        recovery = estimate_recovery(dataset_id, incidents, analyses, cfg.config_hash)
        db.put_artifact(con, dataset_id, RECOVERY, recovery)
    return run


def _write(
    con: duckdb.DuckDBPyConnection,
    dataset_id: str,
    analyses: list[RootCauseAnalysis],
    recs: list[Recommendation],
) -> None:
    rca_frame = pl.DataFrame(
        [
            {
                "dataset_id": dataset_id,
                "incident_id": a.incident_id,
                "start_ts": a.start_ts,
                "severity": str(a.severity),
                "explained": a.explained,
                "top_kind": a.hypotheses[0].kind if a.hypotheses else None,
                "n_hypotheses": len(a.hypotheses),
                "payload_json": a.model_dump_json(),
            }
            for a in analyses
        ],
        schema={
            "dataset_id": pl.String,
            "incident_id": pl.String,
            "start_ts": pl.Datetime("us"),
            "severity": pl.String,
            "explained": pl.Boolean,
            "top_kind": pl.String,
            "n_hypotheses": pl.Int64,
            "payload_json": pl.String,
        },
    )
    db.replace_rows(con, "root_causes", dataset_id, rca_frame)
    rec_frame = pl.DataFrame(
        [
            {
                "dataset_id": dataset_id,
                "recommendation_id": r.recommendation_id,
                "incident_id": r.incident_id,
                "playbook_id": r.playbook_id,
                "kind": r.kind,
                "priority": r.priority,
                "payload_json": r.model_dump_json(),
            }
            for r in recs
        ],
        schema={
            "dataset_id": pl.String,
            "recommendation_id": pl.String,
            "incident_id": pl.String,
            "playbook_id": pl.String,
            "kind": pl.String,
            "priority": pl.String,
            "payload_json": pl.String,
        },
    )
    db.replace_rows(con, "recommendations", dataset_id, rec_frame)

"""Score root-cause hypotheses against the labels where the labels say anything about the cause.

BGL alert lines carry a failure category (KERNDTLB, KERNSTOR, APPSEV, ...). For each incident whose window
holds labelled lines, the dominant category is the reference. A pick (a template) "points at" a category
when most of its lines in the window carry it. We compare the analysis's top-ranked hypotheses with two
naive baselines: the most frequent template in the window, and the most frequent ERROR/CRITICAL template.
This tests whether the analysis points at the labelled failure type, not whether it finds a deeper cause.

OpenStack labels name 4 instances but no cause, so hypotheses are listed, not scored.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, datetime

import duckdb

from logpulse.config import Settings
from logpulse.domain.models import Incident, RcaEvaluation, RcaRun, RcaScore, RootCauseAnalysis
from logpulse.evaluation.detection import rate
from logpulse.rca.config import DEFAULT, RcaConfig
from logpulse.rca.pipeline import ARTIFACT as RUN_ARTIFACT
from logpulse.storage import db

ARTIFACT = "rca_evaluation"
UNLABELLED = "(unlabelled)"


def _analyses(con: duckdb.DuckDBPyConnection, dataset_id: str) -> list[RootCauseAnalysis]:
    rows = con.execute(
        "SELECT payload_json FROM root_causes WHERE dataset_id = ? ORDER BY incident_id", [dataset_id]
    ).fetchall()
    return [RootCauseAnalysis.model_validate_json(r[0]) for r in rows]


def window_categories(
    con: duckdb.DuckDBPyConnection, start: datetime, end: datetime
) -> tuple[dict[str, Counter], Counter, Counter]:
    """Per template: label categories of its lines in [start, end); all lines; ERROR/CRITICAL lines."""
    rows = con.execute(
        """SELECT x.template_id, coalesce(g.category, ?) AS cat, count(*) AS n,
                  count(*) FILTER (WHERE e.level IN ('ERROR', 'CRITICAL')) AS severe
           FROM events e JOIN event_templates x USING (dataset_id, event_seq)
           LEFT JOIN ground_truth g
             ON g.dataset_id = e.dataset_id AND g.unit_id = e.source_file || ':' || e.line_no
           WHERE e.dataset_id = 'bgl' AND e.ts >= ? AND e.ts < ?
           GROUP BY ALL
           ORDER BY ALL""",
        [UNLABELLED, start, end],
    ).fetchall()
    cats: dict[str, Counter] = defaultdict(Counter)
    total: Counter = Counter()
    severe: Counter = Counter()
    for tpl, cat, n, sev in rows:
        cats[tpl][cat] += n
        total[tpl] += n
        severe[tpl] += sev
    return cats, total, severe


def points_at(template: str | None, cats: dict[str, Counter]) -> str | None:
    """The category most of this template's lines carry (None if mostly unlabelled or absent)."""
    if template is None or template not in cats:
        return None
    counts = cats[template]
    cat = _mode(counts)
    # A tie with the unlabelled lines is not "most of its lines": count it as pointing nowhere.
    if cat is None or counts[UNLABELLED] >= counts[cat]:
        return None
    return cat


def _mode(counter: Counter) -> str | None:
    """Most frequent labelled category; ties go to the alphabetically first so reruns agree."""
    items = [(c, n) for c, n in counter.items() if c != UNLABELLED and n > 0]
    return min(items, key=lambda x: (-x[1], x[0]))[0] if items else None


def _top(counter: Counter) -> str | None:
    items = [(t, n) for t, n in counter.items() if n > 0]
    return min(items, key=lambda x: (-x[1], x[0]))[0] if items else None


def _bgl(
    con: duckdb.DuckDBPyConnection, analyses: list[RootCauseAnalysis]
) -> tuple[list[RcaScore], list[str]]:
    hits: dict[str, int] = Counter()
    scorable = 0
    skipped = 0
    for a in analyses:
        cats, total, severe = window_categories(con, a.start_ts, a.end_ts)
        labelled = Counter()
        for c in cats.values():
            for cat, n in c.items():
                if cat != UNLABELLED:
                    labelled[cat] += n
        if not labelled:
            skipped += 1
            continue
        scorable += 1
        ref = _mode(labelled)
        picks = [h.subject for h in a.hypotheses if h.kind in ("unusual_template", "new_template")]
        hits["rca1"] += points_at(picks[0] if picks else None, cats) == ref
        hits["rca3"] += any(points_at(p, cats) == ref for p in picks[:3])
        hits["freq"] += points_at(_top(total), cats) == ref
        hits["error"] += points_at(_top(severe), cats) == ref
    methods = [
        ("root-cause analysis, first-ranked hypothesis", 1, "rca1"),
        ("root-cause analysis, any of the top 3", 3, "rca3"),
        ("baseline: most frequent template in the window", 1, "freq"),
        ("baseline: most frequent ERROR/CRITICAL template in the window", 1, "error"),
    ]
    scores = [
        RcaScore(method=m, top_k=k, incidents=scorable, hits=rate(hits[key], scorable))
        for m, k, key in methods
    ]
    notes = [
        f"{scorable} of {len(analyses)} incidents have labelled alert lines in their window and are scored; "
        f"{skipped} have none (no reference category).",
        "Reference: the alert category carried by most labelled lines in the incident window. A pick "
        "is a hit "
        "when most of its lines in the window carry that category. An incident with no supported template "
        "hypothesis counts as a miss for the analysis.",
        "This checks whether the analysis points at the labelled failure type. BGL labels do not record "
        "deeper causes, so a hit does not show the cause was found.",
        "Labels were read only here, after the analysis was stored; no setting was tuned on them.",
    ]
    return scores, notes


def _openstack(con: duckdb.DuckDBPyConnection, analyses: list[RootCauseAnalysis]) -> tuple[dict, list[str]]:
    labelled = [
        r[0]
        for r in con.execute(
            "SELECT unit_id FROM ground_truth WHERE dataset_id = 'openstack' ORDER BY unit_id"
        ).fetchall()
    ]
    unit_of = dict(
        con.execute("SELECT anomaly_id, unit_id FROM anomalies WHERE dataset_id = 'openstack'").fetchall()
    )
    incident_of = {}
    for (payload,) in con.execute(
        "SELECT payload_json FROM incidents WHERE dataset_id = 'openstack' ORDER BY incident_id"
    ).fetchall():
        inc = Incident.model_validate_json(payload)
        for aid in inc.anomaly_ids:
            incident_of.setdefault(unit_of.get(aid), inc.incident_id)
    by_id = {a.incident_id: a for a in analyses}
    checks = {}
    for unit in labelled:
        a = by_id.get(incident_of.get(unit, ""))
        if a is None:
            checks[unit] = "not in any incident"
        elif a.hypotheses:
            h = a.hypotheses[0]
            checks[unit] = f"{a.incident_id}: {h.statement} ({h.support})"
        else:
            checks[unit] = f"{a.incident_id}: no supported hypothesis"
    notes = [
        "OpenStack labels name 4 anomalous instances but not the injected fault, so no hypothesis can be "
        "scored as right or wrong. The first-ranked hypothesis for each labelled instance is listed instead.",
        "Every scored build ran on one compute host and no two builds ever overlapped, so contention "
        "is ruled "
        "out by the data rather than by assumption.",
    ]
    return checks, notes


def evaluate_rca(dataset_id: str, settings: Settings, cfg: RcaConfig = DEFAULT) -> RcaEvaluation:
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        run = db.get_artifact(con, dataset_id, RUN_ARTIFACT, RcaRun)
        if run is None:
            raise LookupError(f"No root-cause analysis for '{dataset_id}'. Run: logpulse rca {dataset_id}")
        if run.config_hash != cfg.config_hash:
            raise LookupError(
                f"Stored analysis used config {run.config_hash}; rerun: logpulse rca {dataset_id}"
            )
        analyses = _analyses(con, dataset_id)
        scores: list[RcaScore] = []
        checks: dict[str, str] = {}
        if dataset_id == "bgl":
            scores, notes = _bgl(con, analyses)
        elif dataset_id == "openstack":
            checks, notes = _openstack(con, analyses)
        else:
            raise KeyError(dataset_id)
        ev = RcaEvaluation(
            dataset_id=dataset_id,
            generated_at=datetime.now(UTC),
            rca_config_hash=cfg.config_hash,
            scores=scores,
            checks=checks,
            notes=notes,
        )
        db.put_artifact(con, dataset_id, ARTIFACT, ev)
    return ev

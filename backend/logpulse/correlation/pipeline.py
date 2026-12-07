"""Turn stored anomalies into incidents with evidence graphs and store them."""

from __future__ import annotations

import time
from collections import Counter
from datetime import UTC, datetime

import polars as pl

from logpulse.config import Settings
from logpulse.correlation.config import DEFAULT, CorrelationConfig
from logpulse.correlation.context import Member, build_members, hub_requests
from logpulse.correlation.engine import group
from logpulse.correlation.graph import build_graph
from logpulse.detection.pipeline import ARTIFACT as DETECTION_RUN
from logpulse.domain.models import (
    Anomaly,
    CorrelationLink,
    CorrelationRun,
    DetectionRun,
    EvidenceRef,
    Incident,
    Severity,
)
from logpulse.storage import db

ARTIFACT = "correlation_run"
METHOD = (
    "Anomalies are linked when they share a VM session or request id (any time apart), or when they are "
    "within one analysis bin of each other AND share a template, a BGL rack-midplane or, for VM builds, "
    "the logging service. Incidents are the connected groups. Grouping is retrospective: an incident "
    "lists every member found over the whole replay; detected_at is its first member's alert time."
)
_RANK = {Severity.LOW: 0, Severity.MEDIUM: 1, Severity.HIGH: 2, Severity.CRITICAL: 3}
_KIND = {
    "lifecycle_phase_timing": "Slow VM build",
    "lifecycle_outcome_timing": "Slow VM build",
    "lifecycle_sequence": "Unusual VM lifecycle",
    "template_burst": "Template burst",
    "new_template": "New log templates",
}


def _title(members: list[Member]) -> str:
    kinds = list(dict.fromkeys(_KIND.get(m.anomaly.detector, m.anomaly.detector) for m in members))
    sessions = sorted({s for m in members if m.anomaly.unit_type == "session" for s in m.sessions})
    head = " + ".join(kinds)
    if sessions:
        who = f"instance {sessions[0][:8]}" if len(sessions) == 1 else f"{len(sessions)} instances"
        return f"{head}: {who}"
    templates = sorted(
        {t for m in members for t in m.templates}, key=lambda t: int(t[1:]) if t[1:].isdigit() else 0
    )
    shown = ", ".join(templates[:3]) + (" …" if len(templates) > 3 else "")
    return f"{head}: {shown}" if shown else head


def _summary(members: list[Member], links: list[CorrelationLink], gap_s: float) -> str:
    dets = Counter(m.anomaly.detector.replace("_", " ") for m in members)
    parts = ", ".join(f"{n} {d}" for d, n in dets.most_common())
    if not links:
        return f"Single anomaly ({parts}); nothing correlated with it within {gap_s:g} s or by shared ids."
    bases = sorted({b for lk in links for b in lk.basis})
    locs = sorted({loc for m in members for loc in m.locations})
    where = f" Locations: {', '.join(locs[:4])}{' …' if len(locs) > 4 else ''}." if locs else ""
    return f"{len(members)} anomalies ({parts}), linked by {', '.join(bases).replace('_', ' ')}.{where}"


def build_incidents(
    dataset_id: str, groups: list[tuple[list[Member], list[CorrelationLink]]], gap_s: float
) -> list[Incident]:
    out = []
    for n, (members, links) in enumerate(groups, start=1):
        anomalies = [m.anomaly for m in members]
        sev = max((a.severity for a in anomalies), key=_RANK.__getitem__)
        evidence = [EvidenceRef(kind="anomaly", ref=a.anomaly_id, note=a.title) for a in anomalies]
        evidence += [
            EvidenceRef(kind="session", ref=s, note="VM instance")
            for s in sorted({s for m in members for s in m.sessions})[:20]
        ]
        evidence += [
            EvidenceRef(kind="template", ref=t, note="involved template")
            for t in sorted({t for m in members for t in m.templates})[:20]
        ]
        out.append(
            Incident(
                incident_id=f"INC-{n:04d}",
                dataset_id=dataset_id,
                start_ts=min(a.start_ts for a in anomalies),
                end_ts=max(a.end_ts for a in anomalies),
                detected_at=min((a.detected_at for a in anomalies if a.detected_at), default=None),
                severity=sev,
                title=_title(members),
                summary=_summary(members, links, gap_s),
                anomaly_ids=[a.anomaly_id for a in anomalies],
                services=sorted({a.service for a in anomalies if a.service}),
                components=sorted({a.component for a in anomalies if a.component}),
                correlation_basis=sorted({b for lk in links for b in lk.basis}),
                evidence=evidence,
                links=links,
            )
        )
    return out


def correlate_dataset(
    dataset_id: str, settings: Settings, cfg: CorrelationConfig = DEFAULT
) -> CorrelationRun:
    started = time.perf_counter()
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        det = db.get_artifact(con, dataset_id, DETECTION_RUN, DetectionRun)
        if det is None:
            raise LookupError(f"No detection run for '{dataset_id}'. Run: logpulse detect {dataset_id}")
        rows = con.execute(
            "SELECT detector, payload_json FROM anomalies WHERE dataset_id = ? "
            "ORDER BY detected_at, anomaly_id",
            [dataset_id],
        ).fetchall()
        is_base = [d.startswith("baseline") for d, _ in rows]
        anomalies = [
            Anomaly.model_validate_json(p)
            for (_, p), b in zip(rows, is_base, strict=True)
            if cfg.include_baselines or not b
        ]
        hubs = hub_requests(con, dataset_id, cfg)
        members = build_members(con, dataset_id, anomalies, set(hubs), cfg)
        gap = cfg.link_gap_s(dataset_id)
        groups = group(members, gap)
        incidents = build_incidents(dataset_id, groups, gap)
        records = []
        for inc, (ms, links) in zip(incidents, groups, strict=True):
            graph = build_graph(con, dataset_id, inc, ms, links, cfg)
            records.append(
                {
                    "dataset_id": dataset_id,
                    "incident_id": inc.incident_id,
                    "start_ts": inc.start_ts,
                    "end_ts": inc.end_ts,
                    "detected_at": inc.detected_at,
                    "severity": inc.severity.value,
                    "n_anomalies": len(inc.anomaly_ids),
                    "bases": ",".join(inc.correlation_basis),
                    "payload_json": inc.model_dump_json(),
                    "graph_json": graph.model_dump_json(),
                }
            )
        frame = pl.DataFrame(
            records,
            schema={
                "dataset_id": pl.String,
                "incident_id": pl.String,
                "start_ts": pl.Datetime("us"),
                "end_ts": pl.Datetime("us"),
                "detected_at": pl.Datetime("us"),
                "severity": pl.String,
                "n_anomalies": pl.Int64,
                "bases": pl.String,
                "payload_json": pl.String,
                "graph_json": pl.String,
            },
        )
        db.replace_rows(con, "incidents", dataset_id, frame)
        db.clear_rca(con, dataset_id)  # analyses refer to the previous incidents
        basis_counts = Counter(b for _, links in groups for lk in links for b in lk.basis)
        run = CorrelationRun(
            dataset_id=dataset_id,
            generated_at=datetime.now(UTC),
            config_hash=cfg.config_hash,
            config=cfg.as_dict(),
            detection_config_hash=det.config_hash,
            method=METHOD,
            anomalies_grouped=len(anomalies),
            baseline_anomalies_excluded=0 if cfg.include_baselines else sum(is_base),
            incidents=len(incidents),
            multi_anomaly_incidents=sum(len(i.anomaly_ids) > 1 for i in incidents),
            basis_counts=dict(sorted(basis_counts.items())),
            hub_keys_excluded=hubs,
            duration_s=round(time.perf_counter() - started, 2),
        )
        db.put_artifact(con, dataset_id, ARTIFACT, run)
    return run

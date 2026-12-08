"""Read-only incident queries shared by the API and (later) the advisor."""

from __future__ import annotations

from typing import Literal

import duckdb

from logpulse.correlation.timeline import build_timeline
from logpulse.domain.models import (
    Anomaly,
    EvidenceGraph,
    Incident,
    IncidentDetail,
    IncidentPage,
    IncidentTimeline,
    RecoveryRun,
    RiskTierRun,
    RootCauseAnalysis,
)
from logpulse.storage import db

IncidentSort = Literal["time", "severity", "size"]
_SEVERITY_RANK = "CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END"


def incidents_page(
    con: duckdb.DuckDBPyConnection,
    dataset_id: str,
    *,
    severity: str | None = None,
    basis: str | None = None,
    min_anomalies: int = 1,
    sort: IncidentSort = "time",
    limit: int = 50,
    offset: int = 0,
) -> IncidentPage:
    where, params = ["dataset_id = ?", "n_anomalies >= ?"], [dataset_id, min_anomalies]
    if severity:
        where.append("severity = ?")
        params.append(severity)
    if basis:
        where.append("list_contains(string_split(bases, ','), ?)")
        params.append(basis)
    clause = " AND ".join(where)
    order = {
        "time": "coalesce(detected_at, start_ts), incident_id",
        "severity": f"{_SEVERITY_RANK}, n_anomalies DESC, incident_id",
        "size": "n_anomalies DESC, incident_id",
    }[sort]
    total = db.first(con.execute(f"SELECT count(*) FROM incidents WHERE {clause}", params))[0]
    rows = con.execute(
        f"SELECT payload_json FROM incidents WHERE {clause} ORDER BY {order} LIMIT ? OFFSET ?",
        [*params, limit, offset],
    ).fetchall()
    return IncidentPage(total=total, items=[Incident.model_validate_json(r[0]) for r in rows])


def incident_detail(
    con: duckdb.DuckDBPyConnection, dataset_id: str, incident_id: str
) -> IncidentDetail | None:
    row = db.first(
        con.execute(
            "SELECT payload_json, graph_json FROM incidents WHERE dataset_id = ? AND incident_id = ?",
            [dataset_id, incident_id],
        )
    )
    if row is None:
        return None
    inc = Incident.model_validate_json(row[0])
    rows = con.execute(
        "SELECT payload_json FROM anomalies WHERE dataset_id = ? "
        "AND anomaly_id IN (SELECT unnest(?::VARCHAR[])) ORDER BY detected_at, anomaly_id",
        [dataset_id, inc.anomaly_ids],
    ).fetchall()
    return IncidentDetail(
        incident=inc,
        anomalies=[Anomaly.model_validate_json(r[0]) for r in rows],
        graph=EvidenceGraph.model_validate_json(row[1]),
    )


def incident_timeline(
    con: duckdb.DuckDBPyConnection, dataset_id: str, incident_id: str
) -> IncidentTimeline | None:
    """The incident's timeline from stored results; stages not run yet are simply left out."""
    detail = incident_detail(con, dataset_id, incident_id)
    if detail is None:
        return None
    tiers = db.get_artifact(con, dataset_id, "incident_risk", RiskTierRun)
    recovery = db.get_artifact(con, dataset_id, "incident_recovery", RecoveryRun)
    row = db.first(
        con.execute(
            "SELECT payload_json FROM root_causes WHERE dataset_id = ? AND incident_id = ?",
            [dataset_id, incident_id],
        )
    )
    return build_timeline(
        detail.incident,
        detail.anomalies,
        next((t for t in tiers.tiers if t.incident_id == incident_id), None) if tiers else None,
        RootCauseAnalysis.model_validate_json(row[0]) if row else None,
        next((r for r in recovery.estimates if r.incident_id == incident_id), None) if recovery else None,
    )

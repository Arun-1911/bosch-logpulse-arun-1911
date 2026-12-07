"""Lead time and false alarms of stored forecasts. Reads ``ground_truth``; forecasting code never does."""

from __future__ import annotations

import statistics
from datetime import UTC, datetime, timedelta

import duckdb
import numpy as np

from logpulse.config import Settings
from logpulse.detection.windows import load_windows
from logpulse.domain.models import Anomaly, Forecast, LeadTimeScore, PredictionEvaluation, PredictionRun
from logpulse.evaluation.detection import ABNORMAL, NORMAL1, NORMAL2, alert_episodes, bgl_alert_times, rate
from logpulse.prediction import forecast as fc
from logpulse.prediction.config import DEFAULT, PredictionConfig
from logpulse.prediction.pipeline import ARTIFACT as RUN_ARTIFACT
from logpulse.storage import db

ARTIFACT = "prediction_evaluation"


def _forecasts(con: duckdb.DuckDBPyConnection, dataset_id: str) -> list[Forecast]:
    rows = con.execute(
        "SELECT payload_json FROM forecasts WHERE dataset_id = ? ORDER BY issued_at", [dataset_id]
    ).fetchall()
    return [Forecast.model_validate_json(r[0]) for r in rows]


def window_scores(
    method: str,
    threshold: float | None,
    against: str,
    segment: str,
    issued: list[datetime],
    warn: list[bool],
    horizon: timedelta,
    events: list[datetime],
    with_lead: bool,
) -> LeadTimeScore:
    """Each forecast covers [issued, issued + horizon). An event is warned if a warning's window holds it."""
    ev = np.array(sorted(events), dtype="datetime64[us]")
    iss = np.array(issued, dtype="datetime64[us]")
    hz = np.timedelta64(int(horizon.total_seconds() * 1e6), "us")
    lo = np.searchsorted(ev, iss, side="left")
    hi = np.searchsorted(ev, iss + hz, side="left")
    contains = hi > lo
    w = np.array(warn, dtype=bool)
    hits = int((contains & w).sum())
    warned_events = set()
    leads: list[float] = []
    for k in np.flatnonzero(w):
        for e in range(lo[k], hi[k]):
            if e not in warned_events:
                warned_events.add(e)
    # lead: from the first warning whose window holds the event
    if with_lead:
        for e in sorted(warned_events):
            first = np.flatnonzero(w & (iss <= ev[e]) & (iss + hz > ev[e]))
            leads.append(float((ev[e] - iss[first[0]]) / np.timedelta64(1, "s")))
    n = len(issued)
    base = float(contains.mean()) if n else None
    prec = rate(hits, int(w.sum()))
    days = (issued[-1] - issued[0]).total_seconds() / 86400 if n > 1 else None
    return LeadTimeScore(
        method=method,
        threshold=threshold,
        against=against,  # type: ignore[arg-type]
        segment=segment,
        labelled=against == "labels",
        forecasts=n,
        warnings=int(w.sum()),
        precision=prec,
        recall=rate(len(warned_events), len(ev)),
        base_rate=round(base, 4) if base is not None else None,
        lift=round(prec.value / base, 3) if prec.value is not None and base else None,
        warnings_per_day=round(int(w.sum()) / days, 3) if days else None,
        median_lead_s=round(statistics.median(leads), 1) if leads else None,
        lead_quartiles_s=[round(float(q), 1) for q in np.percentile(leads, [25, 50, 75])] if leads else [],
    )


def _bgl(con: duckdb.DuckDBPyConnection, cfg: PredictionConfig):  # noqa: ANN202
    fs = [f for f in _forecasts(con, "bgl") if f.score is not None]
    if not fs:
        return [], ["No forecasts were issued (not enough training history)."]
    issued = [f.issued_at for f in fs]
    horizon = timedelta(seconds=fs[0].horizon_s or 3600)
    start, stop = issued[0], issued[-1] + horizon
    labels = [s for s, _ in alert_episodes(bgl_alert_times(con)) if start <= s < stop]
    g = fc.HourGrid.from_windows(load_windows(con, "bgl"))
    severe, onset = fc.severe_onsets(g, cfg)
    derived = [g.hours[h] for h in np.flatnonzero(onset) if start <= g.hours[h] < stop]
    hour_index = {h: i for i, h in enumerate(g.hours)}
    persistence = [bool(severe[hour_index[f.issued_at - timedelta(hours=1)]]) for f in fs]
    methods: list[tuple[str, float | None, list[bool]]] = [
        (f"model, risk index >= {t:g}", t, [f.risk_index is not None and f.risk_index >= t for f in fs])
        for t in cfg.report_thresholds
    ]
    methods.append(("baseline: severe activity in the last hour (persistence)", None, persistence))
    scores = []
    for against, events, lead in (("labels", labels, True), ("derived_target", derived, False)):
        for name, thr, warn in methods:
            scores.append(window_scores(name, thr, against, "BGL.log", issued, warn, horizon, events, lead))
    notes = [
        f"Labelled events: starts of alert episodes (alert lines less than 1 h apart) between the first "
        f"forecast ({start}) and the end of the last forecast window: {len(labels)} episodes.",
        "Derived target: severe-activity onsets, the quantity the model was trained on (no labels).",
        "Lead time is measured from the end of the hour in which the forecast was made to the first alert "
        "line of the episode, so it lies between 0 and the 1 h horizon. Hourly bins limit how early a "
        "warning can be.",
        "base_rate: share of all forecast windows that contain an event; lift = precision / base_rate.",
        "Thresholds 80, 90 and 95 were all fixed in advance and are all reported; 90 is the one used for "
        "warnings in the UI.",
    ]
    return scores, notes


def _openstack(con: duckdb.DuckDBPyConnection):  # noqa: ANN202
    from logpulse.detection import lifecycle as lc_mod
    from logpulse.detection.config import DEFAULT as DETECTION

    anomalies = {
        (d, u): Anomaly.model_validate_json(p)
        for d, u, p in con.execute(
            "SELECT detector, unit_id, payload_json FROM anomalies WHERE dataset_id = 'openstack' "
            "AND detector IN ('lifecycle_phase_timing', 'lifecycle_outcome_timing')"
        ).fetchall()
    }
    warns = {u: a for (d, u), a in anomalies.items() if d == "lifecycle_phase_timing"}
    slow = {u: a for (d, u), a in anomalies.items() if d == "lifecycle_outcome_timing"}
    lifecycles, _ = lc_mod.load_lifecycles(con, "openstack")
    w_end = lc_mod.warmup_end(lifecycles, DETECTION.warmup_lifecycles)
    scored = [lc for lc in lifecycles if w_end is not None and lc.start_ts >= w_end]
    labels = {
        r[0]
        for r in con.execute(
            "SELECT unit_id FROM ground_truth WHERE dataset_id = 'openstack' AND unit_type = 'instance'"
        ).fetchall()
    }
    scores = []
    for seg in (ABNORMAL, NORMAL1, NORMAL2):
        units = {lc.instance for lc in scored if lc.segment == seg}
        end = {lc.instance: lc.end_ts for lc in scored if lc.segment == seg}
        warned = units & set(warns)
        targets = [("derived_target", units & set(slow))]
        if seg == ABNORMAL:
            targets.append(("labels", units & labels))
        for against, positives in targets:
            hits = warned & positives
            leads = sorted(
                (end[u] - (warns[u].detected_at or warns[u].start_ts)).total_seconds()
                for u in hits
                if end.get(u)
            )
            prec = rate(len(hits), len(warned))
            base = len(positives) / len(units) if units else None
            scores.append(
                LeadTimeScore(
                    method="early warning: phase timing",
                    threshold=None,
                    against=against,  # type: ignore[arg-type]
                    segment=seg,
                    labelled=against == "labels",
                    forecasts=len(units),
                    warnings=len(warned),
                    precision=prec,
                    recall=rate(len(hits), len(positives)),
                    base_rate=round(base, 5) if base is not None else None,
                    lift=round(prec.value / base, 1) if prec.value is not None and base else None,
                    warnings_per_day=None,
                    median_lead_s=round(statistics.median(leads), 1) if leads else None,
                    lead_quartiles_s=[round(float(q), 1) for q in np.percentile(leads, [25, 50, 75])]
                    if leads
                    else [],
                )
            )
    notes = [
        "Units are VM builds scored after the detection warm-up. Lead time runs from the warning to the end "
        "of the build (its last log line).",
        "Derived target: builds whose derived build time exceeds its causal threshold (the outcome "
        "detector). It is observable in every segment, unlike the 4 labels, which cover the abnormal "
        "slice only.",
        "With so few slow builds, intervals are wide; these numbers show the warning precedes the outcome, "
        "not that it generalises.",
    ]
    return scores, notes


def evaluate_prediction(
    dataset_id: str, settings: Settings, cfg: PredictionConfig = DEFAULT
) -> PredictionEvaluation:
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        run = db.get_artifact(con, dataset_id, RUN_ARTIFACT, PredictionRun)
        if run is None:
            raise LookupError(f"No prediction run for '{dataset_id}'. Run: logpulse predict {dataset_id}")
        if run.config_hash != cfg.config_hash:
            raise LookupError(
                f"Stored forecasts used config {run.config_hash}; rerun: logpulse predict {dataset_id}"
            )
        if dataset_id == "bgl":
            scores, notes = _bgl(con, cfg)
        elif dataset_id == "openstack":
            scores, notes = _openstack(con)
        else:
            raise KeyError(dataset_id)
        ev = PredictionEvaluation(
            dataset_id=dataset_id,
            generated_at=datetime.now(UTC),
            prediction_config_hash=cfg.config_hash,
            scores=scores,
            notes=notes,
        )
        db.put_artifact(con, dataset_id, ARTIFACT, ev)
    return ev

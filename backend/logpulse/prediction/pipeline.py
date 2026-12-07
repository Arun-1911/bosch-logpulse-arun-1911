"""Run forecasts in time order and store them (BGL system forecast; OpenStack in-build early warning)."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import polars as pl

from logpulse.config import Settings
from logpulse.detection import lifecycle as lc_mod
from logpulse.detection.config import DEFAULT as DETECTION
from logpulse.detection.pipeline import ARTIFACT as DETECTION_RUN
from logpulse.detection.windows import load_windows
from logpulse.domain.models import (
    Anomaly,
    DetectionRun,
    Driver,
    EvidenceRef,
    Forecast,
    Precursor,
    PredictionRun,
)
from logpulse.prediction import forecast as fc
from logpulse.prediction.config import DEFAULT, PredictionConfig
from logpulse.storage import db

ARTIFACT = "prediction_run"
BGL_TARGET = (
    "start of severe activity (an hour with ERROR/CRITICAL lines after a quiet spell) in the next hour"
)
OS_TARGET = "slow VM build: derived build time ('Took N seconds') above its causal robust threshold"


def _bgl(con, dataset_id: str, cfg: PredictionConfig):  # noqa: ANN001, ANN202
    g = fc.HourGrid.from_windows(load_windows(con, dataset_id))
    scored, fits = fc.rolling_forecast(g, cfg)
    _, onset = fc.severe_onsets(g, cfg)
    y = fc.targets(onset, cfg.horizon_h)
    texts = dict(
        con.execute(
            "SELECT template_id, template FROM templates WHERE dataset_id = ?", [dataset_id]
        ).fetchall()
    )
    rows = []
    for s in scored:
        rows.append(
            Forecast(
                dataset_id=dataset_id,
                scope="system",
                scope_id="BGL",
                issued_at=s.issued_at,
                horizon_s=cfg.horizon_h * 3600.0,
                target=BGL_TARGET,
                score=s.score,
                risk_index=s.risk_index,
                warning=s.warning,
                drivers=[
                    Driver(feature=n, template_id=t, value=round(v, 4), contribution=c)
                    for n, t, v, c in s.drivers
                ],
                evidence=[
                    EvidenceRef(kind="template", ref=t, note=f"{n}: {v:g} lines")
                    for n, t, v, _ in s.drivers
                    if t
                ]
                + [
                    EvidenceRef(
                        kind="metric",
                        ref="trained_through",
                        note=f"model trained on hours up to {g.hours[s.trained_through]}",
                    )
                ]
                if s.trained_through is not None
                else [],
            )
        )
    first = next((r.issued_at for r in rows if r.score is not None), None)
    period = [s.origin for s in scored if s.score is not None]
    known = [o for o in period if o < len(y) and y[o] == y[o]]
    base = float(sum(y[o] for o in known) / len(known)) if known else None
    precursors = [
        Precursor(
            template_id=r["template_id"],
            template=texts.get(r["template_id"], ""),
            present=r["present"],
            followed=r["followed"],
            relative_risk=round(r["rr"], 3) if r["rr"] != float("inf") else None,
            p_value=r["p"],
            q_value=r["q"],
            evidence=[EvidenceRef(kind="template", ref=r["template_id"], note="precursor candidate")]
            + [EvidenceRef(kind="metric", ref="example_hour", note=str(h)) for h in r["examples"]],
        )
        for r in fc.precursors(g, cfg)
    ]
    method = (
        "Rolling origin on an hourly grid: at the end of every hour with data, a logistic regression "
        f"(features: the {cfg.top_templates} most frequent templates so far, counts now and over "
        f"{cfg.lookback_h} h, ERROR/CRITICAL counts, hours since severe activity, new templates) scores "
        f"the next {cfg.horizon_h} h. It is refitted every {cfg.retrain_every_h} h on earlier hours whose "
        "outcome was already observed. The risk index is the percentile of the score among all earlier "
        f"scores; a warning is raised at {cfg.warning_risk_index:g} or above. The target uses logger "
        "severity only; alert labels are never read."
    )
    notes = [
        "Precursors are a retrospective screen over the whole log (quiet hours followed by a severe onset "
        "vs other quiet hours; one-sided Fisher exact test, Benjamini-Hochberg). They describe the data; "
        "they were not used to build the forecasts.",
        "Hours with no log lines are collection gaps: no forecast is issued for them.",
    ]
    targets_in_period = int(sum(onset[o] for o in range(period[0], len(onset)))) if period else 0
    return rows, fits, first, base, precursors, method, notes, targets_in_period, cfg.horizon_h * 3600.0


def _openstack(con, dataset_id: str, cfg: PredictionConfig):  # noqa: ANN001, ANN202
    det = db.get_artifact(con, dataset_id, DETECTION_RUN, DetectionRun)
    if det is None:
        raise LookupError(f"No detection run for '{dataset_id}'. Run: logpulse detect {dataset_id}")
    stored = {
        (d, u): Anomaly.model_validate_json(p)
        for d, u, p in con.execute(
            "SELECT detector, unit_id, payload_json FROM anomalies WHERE dataset_id = ? AND detector IN "
            "('lifecycle_phase_timing', 'lifecycle_outcome_timing')",
            [dataset_id],
        ).fetchall()
    }
    rows = []
    for (d, unit), a in sorted(stored.items(), key=lambda kv: kv[1].detected_at or kv[1].start_ts):
        if d != "lifecycle_phase_timing":
            continue
        rows.append(
            Forecast(
                dataset_id=dataset_id,
                scope="session",
                scope_id=unit,
                issued_at=a.detected_at or a.start_ts,
                horizon_s=None,
                target=OS_TARGET,
                score=a.score,
                risk_index=None,
                warning=True,
                drivers=[
                    Driver(feature=k, value=v, contribution=0.0)
                    for k, v in a.metrics.items()
                    if k.endswith("_observed_s") or k.endswith("_threshold_s")
                ],
                evidence=[EvidenceRef(kind="anomaly", ref=a.anomaly_id, note=a.title)]
                + [e for e in a.evidence if e.kind in ("session", "event")],
            )
        )
    lifecycles, _ = lc_mod.load_lifecycles(con, dataset_id)
    w_end = lc_mod.warmup_end(lifecycles, DETECTION.warmup_lifecycles)
    scored = [lc for lc in lifecycles if w_end is not None and lc.start_ts >= w_end]
    slow = sum(1 for d, _ in stored if d == "lifecycle_outcome_timing")
    method = (
        "In-build early warning: the phase-timing detector fires while a VM build is still running, as soon "
        "as a phase (claim, prepare, boot, spawn) exceeds its robust threshold from earlier builds. The "
        "outcome it anticipates is a slow build by its derived total build time, known only when the build "
        "ends. Both come from the stored detection run, so the same causal replay applies."
    )
    notes = [
        f"Only {slow} builds are slow by the derived outcome, so a template precursor screen would have "
        "no statistical power here and is not computed.",
        "Builds are not given a risk index: a warning is a threshold crossing, not a ranking.",
    ]
    base = slow / len(scored) if scored else None
    first = rows[0].issued_at if rows else None
    return rows, 0, first, base, [], method, notes, slow, None


def predict_dataset(dataset_id: str, settings: Settings, cfg: PredictionConfig = DEFAULT) -> PredictionRun:
    started = time.perf_counter()
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        mined = db.first(
            con.execute("SELECT count(*) FROM event_templates WHERE dataset_id = ?", [dataset_id])
        )
        if not mined or not mined[0]:
            raise LookupError(f"Templates not mined for '{dataset_id}'. Run: logpulse analyse {dataset_id}")
        if dataset_id == "bgl":
            rows, fits, first, base, pre, method, notes, n_targets, horizon = _bgl(con, dataset_id, cfg)
            target = BGL_TARGET
        elif dataset_id == "openstack":
            rows, fits, first, base, pre, method, notes, n_targets, horizon = _openstack(con, dataset_id, cfg)
            target = OS_TARGET
        else:
            raise KeyError(dataset_id)
        frame = pl.DataFrame(
            [
                {
                    "dataset_id": r.dataset_id,
                    "scope": r.scope,
                    "scope_id": r.scope_id,
                    "issued_at": r.issued_at,
                    "score": r.score,
                    "risk_index": r.risk_index,
                    "warning": r.warning,
                    "payload_json": r.model_dump_json(),
                }
                for r in rows
            ],
            schema={
                "dataset_id": pl.String,
                "scope": pl.String,
                "scope_id": pl.String,
                "issued_at": pl.Datetime("us"),
                "score": pl.Float64,
                "risk_index": pl.Float64,
                "warning": pl.Boolean,
                "payload_json": pl.String,
            },
        )
        db.replace_rows(con, "forecasts", dataset_id, frame)
        run = PredictionRun(
            dataset_id=dataset_id,
            generated_at=datetime.now(UTC),
            config_hash=cfg.config_hash,
            config=cfg.as_dict(),
            method=method,
            target_definition=target,
            horizon_s=horizon,
            forecasts=sum(r.score is not None for r in rows) if dataset_id == "bgl" else len(rows),
            first_forecast_at=first,
            retrains=fits,
            warnings=sum(r.warning for r in rows),
            target_events=n_targets,
            base_rate=round(base, 4) if base is not None else None,
            precursors=pre,
            notes=notes,
            duration_s=round(time.perf_counter() - started, 2),
        )
        db.put_artifact(con, dataset_id, ARTIFACT, run)
    return run


def issue_window(f: Forecast) -> tuple[datetime, datetime | None]:
    return f.issued_at, (f.issued_at + timedelta(seconds=f.horizon_s)) if f.horizon_s else None

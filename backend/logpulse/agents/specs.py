"""What each agent is: a name, a role, the CLI command that does the same work, and a run function.

The analysis agents wrap the existing pipeline stages unchanged, so a graph run stores exactly what the
CLI stores. None of them reads labels; the evaluator (evaluator.py) is the only agent that does, and the
graph runs it only after every analysis agent has finished.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from logpulse.config import Settings

Run = Callable[[str, Settings], str]


@dataclass(frozen=True)
class AgentSpec:
    name: str
    role: str
    command: str
    reads_labels: bool
    run: Run


def _templates(ds: str, s: Settings) -> str:
    from logpulse.analytics.pipeline import analyse_dataset

    run, ov = analyse_dataset(ds, s)
    return (
        f"{run.events_mined:,} events -> {run.template_count:,} templates ({run.config_name}); "
        f"{ov.templates_for_90pct} templates cover 90% of lines"
    )


def _detect(ds: str, s: Settings) -> str:
    from logpulse.detection.pipeline import detect_dataset

    run = detect_dataset(ds, s)
    own = [d for d in run.detectors if not d.is_baseline]
    return (
        f"{sum(d.anomalies for d in own):,} anomalies from {len(own)} detectors "
        f"(baselines: {len(run.detectors) - len(own)}; config {run.config_hash})"
    )


def _correlate(ds: str, s: Settings) -> str:
    from logpulse.correlation.pipeline import correlate_dataset

    run = correlate_dataset(ds, s)
    return (
        f"{run.anomalies_grouped:,} anomalies -> {run.incidents:,} incidents, "
        f"{run.multi_anomaly_incidents:,} with several anomalies (config {run.config_hash})"
    )


def _predict(ds: str, s: Settings) -> str:
    from logpulse.prediction.pipeline import predict_dataset

    run = predict_dataset(ds, s)
    return f"{run.forecasts:,} forecasts, {run.warnings:,} warnings (config {run.config_hash})"


def _rca(ds: str, s: Settings) -> str:
    from logpulse.domain.models import RecoveryRun
    from logpulse.rca.pipeline import analyse_dataset
    from logpulse.recovery.pipeline import ARTIFACT
    from logpulse.storage import db

    run = analyse_dataset(ds, s)
    with db.session(s.db_path, read_only=True) as con:
        rec = db.get_artifact(con, ds, ARTIFACT, RecoveryRun)
    clear = f"; time to clear for {rec.with_estimate} of {len(rec.estimates)}" if rec else ""
    return (
        f"{run.incidents} incidents, {run.explained} explained, {run.recommendations} recommendations" + clear
    )


ANALYSIS: tuple[AgentSpec, ...] = (
    AgentSpec("template_miner", "mines log templates in event order", "logpulse analyse", False, _templates),
    AgentSpec("anomaly_detector", "runs the label-free detectors", "logpulse detect", False, _detect),
    AgentSpec(
        "correlator",
        "groups anomalies into incidents, builds evidence graphs and risk tiers",
        "logpulse correlate",
        False,
        _correlate,
    ),
    AgentSpec("forecaster", "issues forecasts in time order", "logpulse predict", False, _predict),
    AgentSpec(
        "root_cause_analyst",
        "ranks hypotheses, writes recommendations and expected time to clear",
        "logpulse rca",
        False,
        _rca,
    ),
)

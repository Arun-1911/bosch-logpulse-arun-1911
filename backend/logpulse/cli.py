"""Command-line entry point: ``logpulse <command>`` (or ``python -m logpulse``)."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Annotated

import typer

from logpulse.config import get_settings
from logpulse.datasets.fetch import FetchError, fetch_dataset, is_raw_available
from logpulse.datasets.registry import DATASETS, get_spec
from logpulse.storage import db

app = typer.Typer(help="LogPulse - predictive incident intelligence", no_args_is_help=True)
agents_app = typer.Typer(help="Run the pipeline as LangGraph agents", no_args_is_help=True)
app.add_typer(agents_app, name="agents")


@app.callback()
def _main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    for stream in (sys.stdout, sys.stderr):  # a Windows console codepage must not crash on model text
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, format="%(levelname)s %(message)s")


@app.command()
def datasets() -> None:
    """List supported datasets and whether their raw files are present."""
    s = get_settings()
    for spec in DATASETS.values():
        state = "present" if is_raw_available(spec, s) else "missing"
        typer.echo(f"{spec.dataset_id:10s} {spec.role:22s} raw={state:8s} {spec.name}")


@app.command()
def fetch(
    dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all",
    archive: Annotated[
        Path | None, typer.Option(help="use an already-downloaded official archive (still MD5-verified)")
    ] = None,
) -> None:
    """Download (resumable), verify and extract official dataset archives into data/raw/<id>/."""
    s = get_settings()
    targets = list(DATASETS) if dataset == "all" else [dataset]
    if archive is not None and len(targets) != 1:
        raise typer.BadParameter("--archive needs a single dataset id")
    for ds in targets:
        spec = get_spec(ds)
        typer.echo(f"fetching {spec.dataset_id} ({spec.archive_size / 2**20:.1f} MiB) ...")
        try:
            out = fetch_dataset(spec, s, archive_path=archive)
        except FetchError as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(f"  ok -> {out}")


@app.command("init-db")
def init_db() -> None:
    """Create or upgrade the DuckDB schema."""
    s = get_settings()
    with db.session(s.db_path) as con:
        db.init_schema(con)
        typer.echo(f"schema v{db.schema_version(con)} ready at {s.db_path}")


@app.command()
def ingest(dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all") -> None:
    """Parse raw files, validate the event contract and store events + ground truth in DuckDB."""
    from logpulse.ingest.common import UnknownLogFormat
    from logpulse.ingest.pipeline import ingest_dataset

    s = get_settings()
    targets = list(DATASETS) if dataset == "all" else [dataset]
    for ds in targets:
        typer.echo(f"ingesting {ds} ...")
        try:
            st = ingest_dataset(ds, s)
        except (FileNotFoundError, UnknownLogFormat, KeyError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(
            f"  {st.events_parsed:,} lines -> events | malformed {st.malformed} | continuation "
            f"{st.continuation_lines} | duplicates {st.duplicates} | out-of-order {st.out_of_order} | "
            f"ground-truth units {st.ground_truth_units:,} | {st.first_ts} -> {st.last_ts} | {st.duration_s}s"
        )


@app.command("fetch-annotations")
def fetch_annotations_cmd(
    dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all",
) -> None:
    """Download the LogHub 2k template annotations (pinned commits, MD5-verified)."""
    from logpulse.datasets.annotations import fetch_annotations

    s = get_settings()
    for ds in list(DATASETS) if dataset == "all" else [dataset]:
        try:
            out = fetch_annotations(ds, s)
        except (FetchError, KeyError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(f"{ds}: annotations ok -> {out}")


@app.command()
def analyse(dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all") -> None:
    """Mine templates (online, in event order) and compute exploratory analytics."""
    from logpulse.analytics.pipeline import analyse_dataset

    s = get_settings()
    for ds in list(DATASETS) if dataset == "all" else [dataset]:
        typer.echo(f"analysing {ds} ...")
        try:
            get_spec(ds)
            run, ov = analyse_dataset(ds, s)
        except (LookupError, KeyError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(
            f"  {run.events_mined:,} events -> {run.template_count:,} templates ({run.config_name}, "
            f"{run.duration_s}s) | {ov.templates_for_90pct} templates cover 90% | "
            f"{ov.singleton_templates} seen once | error share {ov.error_share:.2%}"
        )


@app.command("evaluate-templates")
def evaluate_templates_cmd(
    dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all",
) -> None:
    """Score template grouping against the LogHub 2k annotations (GA and FGA)."""
    from logpulse.evaluation.templates import evaluate_templates

    s = get_settings()
    for ds in list(DATASETS) if dataset == "all" else [dataset]:
        try:
            ev = evaluate_templates(ds, s)
        except (FileNotFoundError, LookupError, KeyError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(f"{ds}: {ev.matched_lines}/{ev.annotated_lines} annotated lines matched stored events")
        for r in ev.results:
            typer.echo(
                f"  {r.variant:9s} {r.mode:8s} GA {r.ga:.3f}  FGA {r.fga:.3f}  "
                f"(groups: reference {r.reference_groups}, predicted {r.predicted_groups})"
            )


@app.command()
def detect(dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all") -> None:
    """Run all anomaly detectors (protocol P1, time-ordered replay) and store the anomalies."""
    from logpulse.detection.pipeline import detect_dataset

    s = get_settings()
    for ds in list(DATASETS) if dataset == "all" else [dataset]:
        typer.echo(f"detecting {ds} ...")
        try:
            get_spec(ds)
            run = detect_dataset(ds, s)
        except (LookupError, KeyError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        units = ", ".join(f"{n:,} {u}s" for u, n in run.units_scored.items())
        typer.echo(f"  scored {units} ({run.duration_s}s, config {run.config_hash})")
        for d in run.detectors:
            typer.echo(
                f"  {d.detector:26s} {d.anomalies:7,} {d.unit_type}{' (baseline)' if d.is_baseline else ''}"
            )


@app.command("evaluate-detection")
def evaluate_detection_cmd(
    dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all",
) -> None:
    """Score stored anomalies against labels (P1, plus P2 for OpenStack) with 95% intervals."""
    from logpulse.evaluation.detection import evaluate_detection

    s = get_settings()
    for ds in list(DATASETS) if dataset == "all" else [dataset]:
        try:
            get_spec(ds)
            ev = evaluate_detection(ds, s)
        except (LookupError, KeyError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(f"{ds}:")
        for r in ev.scores:
            if r.labelled:
                p, rc = r.precision, r.recall
                typer.echo(
                    f"  {r.protocol} {r.detector:26s} {r.segment:24s} recall {rc.k}/{rc.n} "
                    f"precision {p.k}/{p.n} F1 {r.f1 if r.f1 is not None else '-'}"
                    + (f" episodes {r.episode_recall.k}/{r.episode_recall.n}" if r.episode_recall else "")
                    + (f" lead {r.median_lead_s}s" if r.median_lead_s is not None else "")
                )
            else:
                a = r.alert_rate
                typer.echo(
                    f"  {r.protocol} {r.detector:26s} {r.segment:24s} alerts {a.k}/{a.n} "
                    f"({1000 * (a.value or 0):.1f} per 1,000, unlabelled)"
                )
        if ds == "bgl":
            _echo_rack_evaluation(s)


def _echo_risk_tiers(s, ds: str) -> None:  # noqa: ANN001
    from logpulse.domain.models import RiskTierRun
    from logpulse.risk.pipeline import ARTIFACT

    with db.session(s.db_path, read_only=True) as con:
        run = db.get_artifact(con, ds, ARTIFACT, RiskTierRun)
    if run is not None:
        tiers = ", ".join(f"{k} {run.counts.get(k, 0)}" for k in ("High", "Med", "Low"))
        raised = sum(t.tier_now != t.tier for t in run.tiers)
        typer.echo(f"  risk tiers: {tiers} ({raised} raised later as racks joined; config {run.config_hash})")


def _echo_rack_evaluation(s) -> None:  # noqa: ANN001
    from logpulse.domain.models import RackEvaluation
    from logpulse.evaluation.detection import RACK_ARTIFACT

    with db.session(s.db_path, read_only=True) as con:
        rev = db.get_artifact(con, "bgl", RACK_ARTIFACT, RackEvaluation)
    if rev is None:
        return
    typer.echo(f"  per-rack scoring (split {rev.split:%Y-%m-%d %H:%M}, config {rev.rack_config_hash}):")
    for r in rev.scores:
        f = lambda v: "-" if v is None else f"{v:.3f}"  # noqa: E731
        typer.echo(
            f"    {r.period:9s} {r.method:24s} window F1 {f(r.window_f1)} (P {f(r.window_precision)} "
            f"R {f(r.window_recall)})  moments/day {f(r.alert_moments_per_day)} detected "
            f"{f(r.moments_detected)} early {f(r.warned_early)} right {f(r.alerts_right)}"
            + ("  [uses labels: comparison]" if r.uses_labels else "")
        )


@app.command()
def correlate(dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all") -> None:
    """Group stored anomalies into incidents and build each incident's evidence graph."""
    from logpulse.correlation.pipeline import correlate_dataset

    s = get_settings()
    for ds in list(DATASETS) if dataset == "all" else [dataset]:
        typer.echo(f"correlating {ds} ...")
        try:
            get_spec(ds)
            run = correlate_dataset(ds, s)
        except (LookupError, KeyError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(
            f"  {run.anomalies_grouped:,} anomalies -> {run.incidents:,} incidents "
            f"({run.multi_anomaly_incidents:,} with several anomalies; "
            f"{run.duration_s}s, config {run.config_hash})"
        )
        for b, n in run.basis_counts.items():
            typer.echo(f"  {b:20s} {n:6,} links")
        _echo_risk_tiers(s, ds)
        for k, n in run.hub_keys_excluded.items():
            typer.echo(f"  excluded hub request {k} ({n:,} sessions)")


@app.command("evaluate-correlation")
def evaluate_correlation_cmd(
    dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all",
) -> None:
    """Check incidents against the labels: incident precision and coverage with 95% intervals."""
    from logpulse.evaluation.correlation import evaluate_correlation

    s = get_settings()
    for ds in list(DATASETS) if dataset == "all" else [dataset]:
        try:
            get_spec(ds)
            ev = evaluate_correlation(ds, s)
        except (LookupError, KeyError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(f"{ds}:")
        for r in ev.scores:
            line = f"  {r.segment:24s} {r.anomalies:5,} anomalies -> {r.incidents:5,} incidents"
            if r.incident_precision and r.positive_coverage:
                p, c = r.incident_precision, r.positive_coverage
                line += f"; matching {p.k}/{p.n}; positives covered {c.k}/{c.n}"
            typer.echo(line + ("" if r.labelled else " (unlabelled)"))


@app.command()
def predict(dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all") -> None:
    """Issue forecasts in time order (BGL rolling origin; OpenStack in-build early warning)."""
    from logpulse.prediction.pipeline import predict_dataset

    s = get_settings()
    for ds in list(DATASETS) if dataset == "all" else [dataset]:
        typer.echo(f"predicting {ds} ...")
        try:
            get_spec(ds)
            run = predict_dataset(ds, s)
        except (LookupError, KeyError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(
            f"  {run.forecasts:,} forecasts, {run.warnings:,} warnings, {run.target_events:,} target events, "
            f"{run.retrains} model fits ({run.duration_s}s, config {run.config_hash})"
        )
        for p in run.precursors[:5]:
            typer.echo(
                f"  precursor {p.template_id:6s} RR "
                f"{f'{p.relative_risk:.1f}' if p.relative_risk is not None else 'unbounded'} "
                f"({p.followed}/{p.present}) q {p.q_value:.3f}"
            )


@app.command("evaluate-prediction")
def evaluate_prediction_cmd(
    dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all",
) -> None:
    """Score forecasts: precision, recall, lift over the base rate, lead time (95% intervals)."""
    from logpulse.evaluation.prediction import evaluate_prediction

    s = get_settings()
    for ds in list(DATASETS) if dataset == "all" else [dataset]:
        try:
            get_spec(ds)
            ev = evaluate_prediction(ds, s)
        except (LookupError, KeyError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(f"{ds}:")
        for r in ev.scores:
            p, c = r.precision, r.recall
            typer.echo(
                f"  {r.against:14s} {r.segment:22s} {r.method[:44]:44s} warnings {r.warnings:5,} "
                f"precision {p.k}/{p.n} recall {c.k}/{c.n} lift {r.lift if r.lift is not None else '-'}"
                + (f" lead {r.median_lead_s}s" if r.median_lead_s is not None else "")
            )


@app.command()
def rca(dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all") -> None:
    """Rank root-cause hypotheses for every incident and derive evidence-linked recommendations."""
    from logpulse.domain.models import RecoveryRun
    from logpulse.rca.pipeline import analyse_dataset

    s = get_settings()
    for ds in list(DATASETS) if dataset == "all" else [dataset]:
        typer.echo(f"analysing root causes for {ds} ...")
        try:
            get_spec(ds)
            run = analyse_dataset(ds, s)
        except (LookupError, KeyError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        kinds = ", ".join(f"{k} {n}" for k, n in run.top_kinds.items()) or "none"
        typer.echo(
            f"  {run.incidents} incidents, {run.explained} explained (strong or moderate support); "
            f"first-ranked: {kinds}"
        )
        typer.echo(
            f"  {run.recommendations} recommendations from {len(run.playbook_hits)} playbook rules "
            f"({run.duration_s}s, config {run.config_hash}, playbook {run.playbook_hash})"
        )
        with db.session(s.db_path, read_only=True) as con:
            rec = db.get_artifact(con, ds, "incident_recovery", RecoveryRun)
        if rec:
            typer.echo(
                f"  time to clear: {rec.with_estimate} of {len(rec.estimates)} incidents have an estimate"
            )


@app.command("evaluate-rca")
def evaluate_rca_cmd(dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all") -> None:
    """Check root-cause hypotheses against labelled failure categories (BGL) or list them (OpenStack)."""
    from logpulse.domain.models import RecoveryEvaluation
    from logpulse.evaluation.rca import evaluate_rca

    s = get_settings()
    for ds in list(DATASETS) if dataset == "all" else [dataset]:
        try:
            get_spec(ds)
            ev = evaluate_rca(ds, s)
        except (LookupError, KeyError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        typer.echo(f"{ds}:")
        for sc in ev.scores:
            h = sc.hits
            ci = f" [{h.ci95.low:.2f}-{h.ci95.high:.2f}]" if h.ci95 else ""
            typer.echo(f"  {sc.method[:62]:62s} {h.k}/{h.n}{ci}")
        for unit, text in ev.checks.items():
            typer.echo(f"  {unit[:8]}: {text}")
        with db.session(s.db_path, read_only=True) as con:
            rec = db.get_artifact(con, ds, "recovery_evaluation", RecoveryEvaluation)
        for sc in rec.scores if rec else []:
            w = sc.within_middle_half
            err = "-" if sc.median_abs_error_min is None else f"{sc.median_abs_error_min:g}"
            typer.echo(
                f"  time to clear, {sc.method[:46]:46s} in middle half {w.k}/{w.n}, median error {err} min"
            )


@app.command()
def ask(
    dataset: Annotated[str, typer.Argument(help="dataset id (one dataset per question)")],
    question: Annotated[str, typer.Argument(help="question in plain language")],
    mode: Annotated[str, typer.Option(help="auto, claude, groq or offline")] = "auto",
) -> None:
    """Ask the advisor a question; the answer cites stored results and shows its grounding check."""
    from logpulse.advisor.service import ask as ask_advisor

    if mode not in ("auto", "claude", "groq", "offline"):
        typer.echo("--mode must be auto, claude, groq or offline", err=True)
        raise typer.Exit(2)
    spec = get_spec(dataset)
    settings = get_settings()
    with db.session(settings.db_path, read_only=True) as con:
        answer = ask_advisor(con, settings, spec.dataset_id, question, mode)  # type: ignore[arg-type]
    typer.echo(answer.answer)
    typer.echo("")
    g = answer.grounding
    who = f"{answer.mode.capitalize()} ({answer.model})" if answer.model else "offline advisor"
    typer.echo(f"-- {who}; tools: {', '.join(c.tool for c in answer.tool_calls) or 'none'}")
    if answer.fallback_reason:
        typer.echo(f"-- {answer.fallback_reason}")
    status = "passed" if g.passed else "FAILED"
    typer.echo(f"-- grounding {status}: {g.cited} citations", nl=False)
    if g.invalid_citations:
        typer.echo(f"; not returned by any tool: {', '.join(g.invalid_citations)}", nl=False)
    if g.unsupported_numbers:
        typer.echo(f"; numbers not in any tool result: {', '.join(g.unsupported_numbers)}", nl=False)
    typer.echo("")


@agents_app.command("run")
def agents_run(
    dataset: Annotated[str, typer.Argument(help="dataset id, or 'all'")] = "all",
    evaluate: Annotated[
        bool, typer.Option(help="score the results against labels after the analysis")
    ] = False,
    start_from: Annotated[str | None, typer.Option("--from", help="first analysis agent to run")] = None,
) -> None:
    """Run the analysis agents in order (after ingest), then the evaluator if asked."""
    from logpulse.agents.graph import run_agents

    s = get_settings()
    failed = False
    for ds in list(DATASETS) if dataset == "all" else [dataset]:
        typer.echo(f"agents on {ds} ...")
        try:
            get_spec(ds)
            run = run_agents(ds, s, evaluate=evaluate, start_from=start_from)
        except (LookupError, KeyError, ValueError) as exc:
            typer.echo(f"ERROR: {exc}", err=True)
            raise typer.Exit(1) from exc
        for st in run.steps:
            mark = "ok" if st.status == "ok" else "FAILED"
            typer.echo(f"  {st.agent:19s} {mark:6s} {st.duration_s:8.1f}s  {st.summary}")
        typer.echo(f"  path: {' -> '.join(run.path)}")
        failed = failed or run.status == "failed"
    if failed:
        raise typer.Exit(1)


@agents_app.command("graph")
def agents_graph() -> None:
    """Print the agent graph as Mermaid."""
    from logpulse.agents.graph import build_graph

    typer.echo(build_graph(get_settings()).get_graph().draw_mermaid())


@app.command()
def serve(
    host: Annotated[str | None, typer.Option()] = None,
    port: Annotated[int | None, typer.Option()] = None,
    reload: Annotated[bool, typer.Option()] = False,
) -> None:
    """Run the HTTP API."""
    import uvicorn

    s = get_settings()
    uvicorn.run(
        "logpulse.api.app:create_app",
        factory=True,
        host=host or s.api_host,
        port=port or s.api_port,
        reload=reload,
    )


if __name__ == "__main__":
    app()

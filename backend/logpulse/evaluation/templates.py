"""Template-mining accuracy against the LogHub 2k annotations (both the original and corrected sets)."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import polars as pl

from logpulse.config import Settings
from logpulse.datasets.annotations import annotation_files, annotation_path
from logpulse.domain.models import GroupingError, GroupingResult, TemplateEvaluation
from logpulse.evaluation.grouping import grouping_scores
from logpulse.storage import db
from logpulse.templates.miner import SELECTION_NOTES, config_for, mine

ARTIFACT = "template_evaluation"


def _timestamp(dataset_id: str, df: pl.DataFrame) -> pl.Expr:
    if dataset_id == "openstack":
        return pl.concat_str("Date", pl.lit(" "), "Time").str.strptime(
            pl.Datetime("us"), "%Y-%m-%d %H:%M:%S%.3f"
        )
    if dataset_id == "bgl":
        return pl.col("Time").str.strptime(pl.Datetime("us"), "%Y-%m-%d-%H.%M.%S%.6f")
    raise KeyError(dataset_id)


def load_annotations(dataset_id: str, path: Path) -> pl.DataFrame:
    """Annotated lines as (line_id, ts, content, ref_id, ref_template)."""
    df = pl.read_csv(path, infer_schema=False)
    return df.select(
        pl.col("LineId").cast(pl.Int64).alias("line_id"),
        _timestamp(dataset_id, df).alias("ts"),
        pl.col("Content").fill_null("").alias("content"),
        pl.col("EventId").alias("ref_id"),
        pl.col("EventTemplate").alias("ref_template"),
    )


def match_events(con: duckdb.DuckDBPyConnection, dataset_id: str, ann: pl.DataFrame) -> pl.DataFrame:
    """Attach the stored event and its template id to each annotated line (null when not found).

    Lines are matched on timestamp + message; repeated identical lines are paired in order.
    """
    con.register("_ann", ann.to_arrow())
    try:
        return db.frame(
            con,
            """WITH a AS (
                 SELECT *, row_number() OVER (PARTITION BY ts, content ORDER BY line_id) AS occ FROM _ann),
               b AS (SELECT min(ts) AS lo, max(ts) AS hi FROM _ann),
               e0 AS (
                 SELECT e.event_seq, e.ts, coalesce(e.message, '') AS content, t.template_id
                 FROM events e LEFT JOIN event_templates t USING (dataset_id, event_seq), b
                 WHERE e.dataset_id = ? AND e.ts BETWEEN b.lo AND b.hi),
               e AS (
                 SELECT *, row_number() OVER (PARTITION BY ts, content ORDER BY event_seq) AS occ FROM e0)
               SELECT a.line_id, a.ref_id, a.ref_template, e.event_seq, e.template_id
               FROM a LEFT JOIN e ON a.ts = e.ts AND a.content = e.content AND a.occ = e.occ
               ORDER BY a.line_id""",
            [dataset_id],
        )
    finally:
        con.unregister("_ann")


def grouping_errors(
    ref: list[str], pred: list[str], names: dict[str, str], top: int = 10
) -> list[GroupingError]:
    by_pred: dict[str, set[str]] = defaultdict(set)
    by_ref: dict[str, set[str]] = defaultdict(set)
    lines: dict[tuple[str, str], int] = defaultdict(int)
    for r, p in zip(ref, pred, strict=True):
        by_pred[p].add(r)
        by_ref[r].add(p)
        lines[(r, p)] += 1
    out = [
        GroupingError(
            kind="merged",
            predicted=[p],
            reference=sorted(names[r] for r in refs),
            lines=sum(lines[(r, p)] for r in refs),
        )
        for p, refs in by_pred.items()
        if len(refs) > 1
    ]
    out += [
        GroupingError(
            kind="split",
            predicted=sorted(preds),
            reference=[names[r]],
            lines=sum(lines[(r, p)] for p in preds),
        )
        for r, preds in by_ref.items()
        if len(preds) > 1
    ]
    return sorted(out, key=lambda e: -e.lines)[:top]


def evaluate_templates(dataset_id: str, settings: Settings) -> TemplateEvaluation:
    files = annotation_files(dataset_id)
    if not files:
        raise KeyError(f"No template annotations registered for '{dataset_id}'")
    for a in files:
        if not annotation_path(a, settings).is_file():
            raise FileNotFoundError(
                f"Annotations for '{dataset_id}' not found. Run: logpulse fetch-annotations {dataset_id}"
            )
    cfg = config_for(dataset_id)
    results: list[GroupingResult] = []
    errors: list[GroupingError] = []
    annotated = matched = 0
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        if not db.first(
            con.execute("SELECT count(*) FROM event_templates WHERE dataset_id = ?", [dataset_id])
        )[0]:
            raise LookupError(f"Templates not mined for '{dataset_id}'. Run: logpulse analyse {dataset_id}")
        for a in files:
            ann = load_annotations(dataset_id, annotation_path(a, settings))
            ref = ann["ref_id"].to_list()
            iso_ids, _ = mine(ann["content"].to_list(), cfg)
            results.append(_result(a.variant, "isolated", ref, iso_ids))
            m = match_events(con, dataset_id, ann).filter(pl.col("template_id").is_not_null())
            annotated, matched = ann.height, m.height
            results.append(_result(a.variant, "in_situ", m["ref_id"].to_list(), m["template_id"].to_list()))
            if a.variant == "corrected":
                names = dict(zip(m["ref_id"], m["ref_template"], strict=True))
                errors = grouping_errors(m["ref_id"].to_list(), m["template_id"].to_list(), names)
        evaluation = TemplateEvaluation(
            dataset_id=dataset_id,
            generated_at=datetime.now(UTC),
            config_name=cfg.name,
            config_hash=cfg.config_hash,
            annotated_lines=annotated,
            matched_lines=matched,
            results=results,
            errors=errors,
            selection_note=SELECTION_NOTES[dataset_id],
        )
        db.put_artifact(con, dataset_id, ARTIFACT, evaluation)
    return evaluation


def _result(variant: str, mode: str, ref: list[str], pred: list[str]) -> GroupingResult:
    s = grouping_scores(ref, pred)
    return GroupingResult(
        variant=variant,
        mode=mode,  # type: ignore[arg-type]
        lines=s.lines,
        ga=round(s.ga, 4),
        fga=round(s.fga, 4),
        reference_groups=s.reference_groups,
        predicted_groups=s.predicted_groups,
        correct_groups=s.correct_groups,
    )

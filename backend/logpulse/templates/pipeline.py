"""Run template mining over one stored dataset and persist per-event template ids."""

from __future__ import annotations

import json
import time

import duckdb
import polars as pl

from logpulse.domain.models import TemplateMiningRun
from logpulse.storage import db
from logpulse.templates.miner import config_for, mine

ARTIFACT = "template_run"


def run_templates(con: duckdb.DuckDBPyConnection, dataset_id: str) -> TemplateMiningRun:
    cfg = config_for(dataset_id)
    started = time.perf_counter()
    total = db.first(con.execute("SELECT count(*) FROM events WHERE dataset_id = ?", [dataset_id]))[0]
    if not total:
        raise LookupError(f"Dataset '{dataset_id}' has no stored events. Run: logpulse ingest {dataset_id}")
    ev = db.frame(
        con,
        "SELECT event_seq, message FROM events "
        "WHERE dataset_id = ? AND parse_status = 'ok' ORDER BY event_seq",
        [dataset_id],
    )
    ids, texts = mine(ev["message"].to_list(), cfg)
    assignments = pl.DataFrame(
        {"dataset_id": dataset_id, "event_seq": ev["event_seq"], "template_id": ids},
        schema={"dataset_id": pl.String, "event_seq": pl.Int64, "template_id": pl.String},
    )
    db.replace_rows(con, "event_templates", dataset_id, assignments)

    agg = db.frame(
        con,
        """SELECT t.template_id, count(*) AS event_count, min(e.event_seq) AS first_seen_seq,
                  min(e.ts) AS first_ts, max(e.ts) AS last_ts
           FROM event_templates t JOIN events e USING (dataset_id, event_seq)
           WHERE t.dataset_id = ? GROUP BY t.template_id""",
        [dataset_id],
    )
    levels: dict[str, dict[str, int]] = {}
    for tid, level, n in con.execute(
        """SELECT t.template_id, coalesce(e.level, 'NONE'), count(*)
           FROM event_templates t JOIN events e USING (dataset_id, event_seq)
           WHERE t.dataset_id = ? GROUP BY 1, 2""",
        [dataset_id],
    ).fetchall():
        levels.setdefault(tid, {})[level] = n
    templates = agg.with_columns(
        pl.lit(dataset_id).alias("dataset_id"),
        pl.col("template_id").replace_strict(texts, return_dtype=pl.String).alias("template"),
        pl.col("template_id")
        .map_elements(lambda t: json.dumps(levels.get(t, {}), sort_keys=True), return_dtype=pl.String)
        .alias("levels_json"),
    )
    db.replace_rows(con, "templates", dataset_id, templates)
    run = TemplateMiningRun(
        dataset_id=dataset_id,
        config_name=cfg.name,
        config_hash=cfg.config_hash,
        config=cfg.as_dict(),
        events_mined=ev.height,
        events_skipped=total - ev.height,
        template_count=templates.height,
        duration_s=round(time.perf_counter() - started, 2),
        method=(
            "Drain3, online in event_seq order. Each event keeps the cluster it joined on arrival "
            "(uses only earlier events); template text shown is the cluster's final text."
        ),
    )
    db.put_artifact(con, dataset_id, ARTIFACT, run)
    return run

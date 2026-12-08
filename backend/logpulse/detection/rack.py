"""BGL per-rack detector, ported from Meghna Mandawra's Agent 2 (BoschHack, a2-0.5).

Each rack's 5-minute windows are compared with that rack's previous 24 hours (median and MAD, the current
window excluded). Signals: suspicious error lines (error lines whose template is not routine), new templates
and rare templates. A load-spike gate drops windows where only the volume rose; flagged windows of one rack
merge into alerts; a 60-minute cooldown holds back repeats; z_hard is raised until the training period stays
within an alert budget (an unlabelled count). Everything is past-only.

The only change from her version: the harmless-template list reads no labels here (``harmless_routine``).
``detect_racks`` also accepts any other list, which the evaluation uses to score her label-trained list as a
comparison without letting labels reach the stored results.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

import duckdb
import numpy as np
import polars as pl
from numpy.lib.stride_tricks import sliding_window_view

from logpulse.detection.config import RACK_DEFAULT, RackConfig
from logpulse.storage import db

SIGNALS = ("susp_errors", "new_templates", "rare_templates")  # signals that can raise an alert
RACK_RE = r"^(R[0-9A-Z]{2})"  # R02-M1-N0-C:J12-U11 -> R02
COUNTS = ("total", "errors", "unique_templates", "new_templates")


@dataclass
class RackResult:
    grid: pl.DataFrame  # rack x window: counts, baselines, z per signal, flag, serious
    events: pl.DataFrame  # kept alerts: event, rack, start, end, alert_time, score, level
    split: datetime
    z_hard: float
    harmless: list[str]
    decisions: list[str] = field(default_factory=list)


def load_rack_logs(con: duckdb.DuckDBPyConnection, dataset_id: str = "bgl") -> pl.DataFrame:
    """One row per timed line: ts, seq, rack (UNKNOWN when the node names none), template, is_error."""
    df = db.frame(
        con,
        """SELECT e.ts, e.event_seq AS seq, e.host, e.level, t.template_id
           FROM events e JOIN event_templates t USING (dataset_id, event_seq)
           WHERE e.dataset_id = ? AND e.ts IS NOT NULL ORDER BY e.ts, e.event_seq""",
        [dataset_id],
    )
    return df.select(
        pl.col("ts").cast(pl.Datetime("us")),
        "seq",
        pl.col("host").str.extract(RACK_RE, 1).fill_null("UNKNOWN").alias("rack"),
        "template_id",
        pl.col("level").is_in(["ERROR", "CRITICAL"]).fill_null(False).alias("is_error"),
    )


def build_windows(logs: pl.DataFrame, cfg: RackConfig = RACK_DEFAULT) -> pl.DataFrame:
    """Rack x 5-minute windows that logged anything: total, errors, unique and first-ever templates."""
    first = logs.with_columns(
        (pl.int_range(0, pl.len()).over("template_id") == 0).alias("is_new")
    )  # logs are in time order, so the first row of a template is its first appearance
    return (
        first.group_by("rack", pl.col("ts").dt.truncate(f"{cfg.window_min}m"))
        .agg(
            pl.len().cast(pl.Int64).alias("total"),
            pl.col("is_error").sum().cast(pl.Int64).alias("errors"),
            pl.col("template_id").n_unique().cast(pl.Int64).alias("unique_templates"),
            pl.col("is_new").sum().cast(pl.Int64).alias("new_templates"),
        )
        .sort("rack", "ts")
    )


def train_split(windows: pl.DataFrame, cfg: RackConfig = RACK_DEFAULT) -> datetime:
    """train_fraction of the span, rounded down to a whole window (her rule)."""
    w = windows.filter(pl.col("rack") != "UNKNOWN")
    t0, t1 = w["ts"].min(), w["ts"].max()
    step = timedelta(minutes=cfg.window_min)
    return t0 + int((t1 - t0) / step * cfg.train_fraction) * step


def harmless_routine(logs: pl.DataFrame, split: datetime, cfg: RackConfig = RACK_DEFAULT) -> list[str]:
    """Error templates that are routine in training: frequent, on many days, never concentrated. No labels."""
    per_day = (
        logs.filter(pl.col("is_error") & (pl.col("ts") < split))
        .group_by("template_id", pl.col("ts").dt.date().alias("day"))
        .agg(pl.len().alias("n"))
    )
    stats = per_day.group_by("template_id").agg(
        pl.col("n").sum().alias("lines"), pl.len().alias("days"), pl.col("n").max().alias("top_day")
    )
    keep = stats.filter(
        (pl.col("lines") >= cfg.harmless_min_lines)
        & (pl.col("days") >= cfg.harmless_min_days)
        & (pl.col("top_day") <= cfg.harmless_max_day_share * pl.col("lines"))
    )
    return sorted(keep["template_id"].to_list())


def prepare(windows: pl.DataFrame, cfg: RackConfig = RACK_DEFAULT) -> pl.DataFrame:
    """Full rack x window grid (empty windows are zeros), with error ratio and log volume."""
    w = windows.filter(pl.col("rack") != "UNKNOWN").select("ts", "rack", *COUNTS)
    step = timedelta(minutes=cfg.window_min)
    times = pl.DataFrame(
        {"ts": pl.datetime_range(w["ts"].min(), w["ts"].max(), step, eager=True)}
    ).with_columns(pl.col("ts").cast(w.schema["ts"]))
    return (
        w.select("rack")
        .unique()
        .join(times, how="cross")
        .join(w, on=["rack", "ts"], how="left")
        .with_columns(pl.col(c).fill_null(0).cast(pl.Int64) for c in COUNTS)
        .with_columns(
            pl.when(pl.col("total") > 0)
            .then(pl.col("errors") / pl.col("total"))
            .otherwise(0.0)
            .alias("error_ratio"),
            pl.col("total").log1p().alias("log_total"),
        )
        .sort("rack", "ts")
    )


def _per_window(
    logs: pl.DataFrame, mask: pl.Expr, name: str, grid: pl.DataFrame, cfg: RackConfig
) -> pl.DataFrame:
    counts = (
        logs.filter(mask)
        .group_by("rack", pl.col("ts").dt.truncate(f"{cfg.window_min}m"))
        .agg(pl.len().cast(pl.Int64).alias(name))
        .with_columns(pl.col("ts").cast(grid.schema["ts"]))
    )
    return (
        grid.join(counts, on=["rack", "ts"], how="left")
        .with_columns(pl.col(name).fill_null(0))
        .sort("rack", "ts")
    )


def add_rare_templates(
    grid: pl.DataFrame, logs: pl.DataFrame, cfg: RackConfig = RACK_DEFAULT
) -> pl.DataFrame:
    """Lines whose template had been seen fewer than rare_min_seen times before that line (past-only)."""
    seen = logs.with_columns(pl.int_range(0, pl.len()).over("template_id").alias("_seen"))
    return _per_window(seen, pl.col("_seen") < cfg.rare_min_seen, "rare_templates", grid, cfg)


def add_suspicious_errors(
    grid: pl.DataFrame, logs: pl.DataFrame, harmless: list[str], cfg: RackConfig = RACK_DEFAULT
) -> pl.DataFrame:
    """Error lines whose template is not on the harmless list."""
    return _per_window(
        logs, pl.col("is_error") & ~pl.col("template_id").is_in(harmless), "susp_errors", grid, cfg
    )


def _z_one_rack(x: np.ndarray, b: int, floor: float) -> tuple[np.ndarray, np.ndarray]:
    """Median and z of each value against the b values before it. NaN while warming up."""
    med = np.full(len(x), np.nan)
    z = np.full(len(x), np.nan)
    if len(x) <= b:
        return med, z
    med[b:] = pl.Series(x).rolling_median(window_size=b).to_numpy()[b - 1 : -1]
    z[b:] = 0.0
    above = np.nonzero(x > med)[0]  # only these can have a positive z (NaN compares False)
    past = sliding_window_view(x, b)  # past[i - b] = x[i-b : i], current value excluded
    for chunk in np.array_split(above, max(1, len(above) // 5000)):
        if len(chunk):
            mad = np.median(np.abs(past[chunk - b] - med[chunk, None]), axis=1)
            z[chunk] = (x[chunk] - med[chunk]) / np.maximum(1.4826 * mad, floor)
    return med, z


def robust_z(grid: pl.DataFrame, cfg: RackConfig = RACK_DEFAULT) -> pl.DataFrame:
    """Adds {signal}_baseline and z_{signal} per rack; grid must be sorted by rack, ts."""
    parts = []
    for part in grid.partition_by("rack", maintain_order=True):
        cols = []
        for c, floor in cfg.mad_floor:
            med, z = _z_one_rack(part[c].to_numpy().astype(float), cfg.baseline_windows, floor)
            cols += [
                pl.Series(f"{c}_baseline", med, nan_to_null=True),
                pl.Series(f"z_{c}", z, nan_to_null=True),
            ]
        parts.append(part.with_columns(cols))
    out = pl.concat(parts)
    return out.with_columns(
        pl.when(pl.col(cnt) >= k).then(pl.col(f"z_{c}")).otherwise(0.0).alias(f"z_{c}")
        for c, cnt, k in cfg.min_count
    )


def fuse(
    grid: pl.DataFrame, z_hard: float, cfg: RackConfig = RACK_DEFAULT, gate: bool = True
) -> pl.DataFrame:
    """flag: a signal reached z_hard and the window is no pure load spike; serious: suspicious errors did."""
    w = grid.with_columns(pl.max_horizontal(pl.col(f"z_{c}").fill_null(0.0) for c in SIGNALS).alias("z_max"))
    spike = (pl.col("z_log_total").fill_null(0.0) > cfg.spike_volume_z) & (pl.col("z_max") < cfg.z_soft)
    w = w.with_columns((spike if gate else pl.lit(False)).alias("is_load_spike"))
    w = w.with_columns(((pl.col("z_max") >= z_hard) & ~pl.col("is_load_spike")).alias("flag"))
    return w.with_columns(
        (pl.col("flag") & (pl.col("z_susp_errors").fill_null(0.0) >= z_hard)).alias("serious")
    )


def to_events(grid: pl.DataFrame, cfg: RackConfig = RACK_DEFAULT) -> pl.DataFrame:
    """Merge flagged windows of one rack that start at most merge_gap_min apart, then apply the cooldown.

    alert_time = end of the first flagged window, the earliest moment the alert could be raised; the level
    comes from that first window. A 'watch' run that turns serious starts a new 'serious' alert there.
    """
    gap = pl.duration(minutes=cfg.merge_gap_min)
    step = pl.duration(minutes=cfg.window_min)
    f = (
        grid.filter(pl.col("flag"))
        .sort("rack", "ts")
        .with_columns(
            ((pl.col("rack") != pl.col("rack").shift()) | (pl.col("ts").diff() > gap))
            .fill_null(True)
            .alias("new_run")
        )
        .with_columns(pl.col("new_run").cum_sum().alias("run"))
        .with_columns(
            (pl.col("new_run") | (pl.col("serious") & (pl.col("serious").cum_sum().over("run") == 1)))
            .cum_sum()
            .alias("event")
        )
    )
    events = (
        f.group_by("event", "rack")
        .agg(
            pl.col("ts").min().alias("start"),
            (pl.col("ts").max() + step).alias("end"),
            (pl.col("ts").min() + step).alias("alert_time"),
            pl.col("z_max").max().alias("score"),
            pl.when(pl.col("serious").sort_by("ts").first())
            .then(pl.lit("serious"))
            .otherwise(pl.lit("watch"))
            .alias("level"),
        )
        .sort("start", "rack")
    )
    return cooldown(events, cfg)


def cooldown(events: pl.DataFrame, cfg: RackConfig = RACK_DEFAULT) -> pl.DataFrame:
    """Hold back repeat alerts on one rack for cooldown_min: a 'watch' waits for any earlier kept alert,
    a 'serious' one only for an earlier serious one. Past-only."""
    quiet = timedelta(minutes=cfg.cooldown_min)
    last_any: dict[str, datetime] = {}
    last_serious: dict[str, datetime] = {}
    keep = []
    for rack, t, level in zip(events["rack"], events["alert_time"], events["level"], strict=True):
        last = last_serious if level == "serious" else last_any
        keep.append(rack not in last or t - last[rack] >= quiet)
        if keep[-1]:
            last_any[rack] = t
            if level == "serious":
                last_serious[rack] = t
    return events.filter(pl.Series(keep, dtype=pl.Boolean))


def alert_moments(events: pl.DataFrame, cfg: RackConfig = RACK_DEFAULT) -> int:
    """Alerts on any rack starting within merge_gap_min of each other count once."""
    n, anchor = 0, None
    for t in events["start"].sort():
        if anchor is None or t - anchor > timedelta(minutes=cfg.merge_gap_min):
            n, anchor = n + 1, t
    return n


def budget_loop(
    grid: pl.DataFrame, split: datetime, cfg: RackConfig = RACK_DEFAULT
) -> tuple[float, list[str]]:
    """Raise z_hard until training alert moments per day fit the budget (an unlabelled count)."""
    train = grid.filter(pl.col("ts") < split)
    days = max((split - grid["ts"].min()).total_seconds() / 86400, 1.0)
    z, log = cfg.z_hard, []
    for attempt in range(cfg.budget_max_tries + 1):
        rate = alert_moments(to_events(fuse(train, z, cfg), cfg), cfg) / days
        if rate <= cfg.budget_per_day:
            log.append(f"{rate:.2f} alert moments/day on training <= {cfg.budget_per_day:g}: z_hard {z:g}")
            break
        if attempt == cfg.budget_max_tries:
            log.append(f"{rate:.2f}/day > {cfg.budget_per_day:g}: budget exceeded, keeping z_hard {z:g}")
            break
        log.append(f"{rate:.2f}/day > {cfg.budget_per_day:g}: z_hard {z:g} -> {z + cfg.budget_step:g}")
        z += cfg.budget_step
    return z, log


def detect_racks(
    logs: pl.DataFrame, cfg: RackConfig = RACK_DEFAULT, harmless: list[str] | None = None
) -> RackResult:
    """Run the whole detector. ``harmless`` defaults to the label-free routine list."""
    windows = build_windows(logs, cfg)
    split = train_split(windows, cfg)
    if harmless is None:
        harmless = harmless_routine(logs, split, cfg)
    grid = prepare(windows, cfg)
    grid = add_rare_templates(grid, logs, cfg)
    grid = add_suspicious_errors(grid, logs, harmless, cfg)
    grid = robust_z(grid, cfg)
    z_hard, decisions = budget_loop(grid, split, cfg)
    grid = fuse(grid, z_hard, cfg)
    events = to_events(grid, cfg)
    decisions = [f"{len(harmless)} routine error templates excluded from suspicious errors"] + decisions
    return RackResult(
        grid=grid, events=events, split=split, z_hard=z_hard, harmless=harmless, decisions=decisions
    )


def evidence_lines(logs: pl.DataFrame, events: pl.DataFrame, harmless: list[str], per_event: int = 5) -> dict:
    """Event -> the first suspicious error lines (seq, template) on its rack inside its span."""
    susp = (
        logs.filter(
            pl.col("is_error") & ~pl.col("template_id").is_in(harmless) & (pl.col("rack") != "UNKNOWN")
        )
        .select("ts", "seq", "rack", "template_id")
        .sort("ts")
    )
    ev = events.select("event", "rack", "start", "end").sort("start")
    joined = (
        susp.join_asof(
            ev, left_on="ts", right_on="start", by="rack", strategy="backward", check_sortedness=False
        )
        .filter(pl.col("event").is_not_null() & (pl.col("ts") < pl.col("end")))
        .group_by("event", maintain_order=True)
        .agg(pl.col("seq").head(per_event), pl.col("template_id").head(per_event))
    )
    return {e: list(zip(s, t, strict=True)) for e, s, t in joined.iter_rows()}

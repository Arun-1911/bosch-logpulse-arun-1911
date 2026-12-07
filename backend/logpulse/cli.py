"""Command-line entry point: ``logpulse <command>`` (or ``python -m logpulse``)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated

import typer

from logpulse.config import get_settings
from logpulse.datasets.fetch import FetchError, fetch_dataset, is_raw_available
from logpulse.datasets.registry import DATASETS, get_spec
from logpulse.storage import db

app = typer.Typer(help="LogPulse - predictive incident intelligence", no_args_is_help=True)


@app.callback()
def _main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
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

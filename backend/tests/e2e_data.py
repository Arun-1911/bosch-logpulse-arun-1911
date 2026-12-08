"""Build a small synthetic data directory for the Playwright end-to-end tests.

Both datasets are generated (no download) and ingested, then the agent graph runs every pipeline stage
and the evaluator on them (`logpulse agents run --evaluate`). Template annotations are not fetched, so the template
accuracy panel shows its empty state.

Usage (from backend/): python -m tests.e2e_data <data_dir>
"""

import shutil
import sys
from pathlib import Path

from logpulse.agents.graph import run_agents
from logpulse.config import Settings
from logpulse.ingest.pipeline import ingest_dataset
from tests.integration.test_rca import add_split_build
from tests.synthetic import write_bgl, write_openstack


def build(data_dir: Path) -> Settings:
    if data_dir.exists():
        shutil.rmtree(data_dir)
    settings = Settings(data_dir=data_dir, _env_file=None)
    write_openstack(settings.raw_dir / "openstack")
    add_split_build(settings.raw_dir / "openstack")
    write_bgl(settings.raw_dir / "bgl", burst_hour=400)
    for ds in ("openstack", "bgl"):
        ingest_dataset(ds, settings)
        run = run_agents(ds, settings, evaluate=True)
        if run.status != "ok":
            raise SystemExit(f"{ds}: agent run failed: {run.steps[-1].summary}")
    return settings


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m tests.e2e_data <data_dir>")
    target = Path(sys.argv[1]).resolve()
    build(target)
    print(f"End-to-end data ready in {target}")

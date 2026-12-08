"""Build a small synthetic data directory for the Playwright end-to-end tests.

Both datasets are generated (no download), then every pipeline stage and evaluation runs on them, the
same as `scripts/setup.ps1` does on the real data. Template annotations are not fetched, so the template
accuracy panel shows its empty state.

Usage (from backend/): python -m tests.e2e_data <data_dir>
"""

import shutil
import sys
from pathlib import Path

from logpulse.config import Settings
from logpulse.evaluation.correlation import evaluate_correlation
from logpulse.evaluation.detection import evaluate_detection
from logpulse.evaluation.prediction import evaluate_prediction
from logpulse.evaluation.rca import evaluate_rca
from logpulse.prediction.pipeline import predict_dataset
from tests.integration.test_rca import add_split_build, run_pipeline
from tests.synthetic import write_bgl, write_openstack


def build(data_dir: Path) -> Settings:
    if data_dir.exists():
        shutil.rmtree(data_dir)
    settings = Settings(data_dir=data_dir, _env_file=None)
    write_openstack(settings.raw_dir / "openstack")
    add_split_build(settings.raw_dir / "openstack")
    write_bgl(settings.raw_dir / "bgl", burst_hour=400)
    for ds in ("openstack", "bgl"):
        run_pipeline(settings, ds)
        predict_dataset(ds, settings)
        for evaluate in (evaluate_detection, evaluate_correlation, evaluate_prediction, evaluate_rca):
            evaluate(ds, settings)
    return settings


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m tests.e2e_data <data_dir>")
    target = Path(sys.argv[1]).resolve()
    build(target)
    print(f"End-to-end data ready in {target}")

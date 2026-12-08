from __future__ import annotations

from datetime import datetime

import polars as pl
import pytest

from logpulse.config import Settings
from logpulse.domain.events import EVENT_SCHEMA, empty_ground_truth
from logpulse.domain.models import IngestStats
from logpulse.ingest.base import ParseOutput


@pytest.fixture
def settings(tmp_path) -> Settings:
    # _env_file=None: a developer's .env (e.g. ANTHROPIC_API_KEY) must not leak into tests
    return Settings(data_dir=tmp_path / "data", _env_file=None)


def make_events(n: int = 3, dataset_id: str = "openstack") -> pl.DataFrame:
    rows = {
        "dataset_id": [dataset_id] * n,
        "event_seq": list(range(n)),
        "record_seq": list(range(n)),
        "parse_status": ["ok"] * n,
        "source_file": ["a.log"] * n,
        "line_no": list(range(1, n + 1)),
        "ts": [datetime(2017, 5, 14, 19, 39, i) for i in range(n)],
        "level": ["INFO"] * n,
        "raw_level": ["INFO"] * n,
        "service": ["nova-compute"] * n,
        "component": ["nova.compute.manager"] * n,
        "host": [None] * n,
        "pid": [2931] * n,
        "session_id": [None] * n,
        "request_id": [None] * n,
        "message": [f"msg {i}" for i in range(n)],
        "raw": [f"raw line {i}" for i in range(n)],
    }
    return pl.DataFrame(rows, schema=EVENT_SCHEMA)


@pytest.fixture
def parse_output() -> ParseOutput:
    ev = make_events()
    stats = IngestStats(
        dataset_id="openstack", files={"a.log": 3}, lines_read=3, events_parsed=3, malformed=0
    )
    return ParseOutput(events=ev, ground_truth=empty_ground_truth(), stats=stats)

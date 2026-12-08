"""Catalogue of supported datasets with their official sources and checksums.

Checksums are the MD5 values published by Zenodo record 8196385 (LogHub, 2023-07-31).
Only datasets approved in docs/DATASET_COMPARISON.md are registered.
"""

from __future__ import annotations

from dataclasses import dataclass, field

ZENODO_RECORD = "https://zenodo.org/records/8196385"


@dataclass(frozen=True)
class DatasetSpec:
    dataset_id: str
    name: str
    domain: str
    description: str
    label_semantics: str
    archive_name: str
    archive_md5: str
    archive_size: int
    log_files: tuple[str, ...]
    label_files: tuple[str, ...] = ()
    extra_files: tuple[str, ...] = ()
    role: str = "primary"
    references: tuple[str, ...] = field(default_factory=tuple)

    @property
    def url(self) -> str:
        return f"{ZENODO_RECORD}/files/{self.archive_name}?download=1"

    @property
    def expected_files(self) -> tuple[str, ...]:
        return self.log_files + self.label_files


OPENSTACK = DatasetSpec(
    dataset_id="openstack",
    name="OpenStack (LogHub)",
    domain="Cloud infrastructure - OpenStack Nova (nova-api, nova-compute, nova-scheduler) on CloudLab",
    description=(
        "Three time slices of one Nova deployment (2017-05-14 to 2017-05-17): one slice with injected "
        "anomalies and two normal slices. 207,820 log lines."
    ),
    label_semantics=(
        "anomaly_labels.txt lists 4 VM instance UUIDs with injected anomalies (instance-level labels, "
        "abnormal slice only). The fault type is not documented. "
        "Unlabelled ERRORs exist in the normal slices."
    ),
    archive_name="OpenStack.tar.gz",
    archive_md5="66bd42c07837a094d9b0ea2d036b5713",
    archive_size=5_394_691,
    log_files=("openstack_abnormal.log", "openstack_normal1.log", "openstack_normal2.log"),
    label_files=("anomaly_labels.txt",),
    role="primary",
    references=("https://github.com/logpai/loghub/tree/master/OpenStack",),
)

BGL = DatasetSpec(
    dataset_id="bgl",
    name="BlueGene/L (LogHub)",
    domain="HPC infrastructure - BlueGene/L supercomputer RAS log, LLNL",
    description="4,747,963 lines over 215 days (2005-06-03 to 2006-01-04), 69,252 node locations.",
    label_semantics=(
        "First column of each line: '-' = non-alert, otherwise an expert alert category tag (41 categories, "
        "348,460 alert lines). Line-level alert tags, not incidents: alerts are grouped into episodes for "
        "evaluation. Severity is not a label (non-alert lines include FATAL)."
    ),
    archive_name="BGL.zip",
    archive_md5="4452953c470f2d95fcb32d5f6e733f7a",
    archive_size=57_489_019,
    log_files=("BGL.log",),
    role="secondary-validation",
    references=("https://github.com/logpai/loghub/tree/master/BGL", "https://www.usenix.org/cfdr-data#hpc4"),
)

DATASETS: dict[str, DatasetSpec] = {d.dataset_id: d for d in (OPENSTACK, BGL)}


def get_spec(dataset_id: str) -> DatasetSpec:
    try:
        return DATASETS[dataset_id.lower()]
    except KeyError as exc:
        known = ", ".join(sorted(DATASETS))
        raise KeyError(f"Unknown dataset '{dataset_id}'. Known datasets: {known}") from exc

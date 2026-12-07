"""Official LogHub 2k template annotations, used only to check template-mining accuracy.

These are *template* annotations (which event template each of 2,000 sampled lines belongs to),
not anomaly labels. Two variants exist and both are pinned to a commit and verified by MD5:

* ``loghub`` - the original annotations in the LogHub repository.
* ``corrected`` - the re-annotated version shipped with logparser (Khan et al., ICSE 2022), which
  fixes inconsistent templates in the original set.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx

from logpulse.config import Settings
from logpulse.datasets.fetch import download, file_digest

LOGHUB_COMMIT = "dd61d0952749ee7963bde24220d1be5ede023033"
LOGPARSER_COMMIT = "d9d4180784cde9afef990eeeb458591011933f9b"
_RAW = "https://raw.githubusercontent.com"


@dataclass(frozen=True)
class AnnotationFile:
    dataset_id: str
    variant: str
    url: str
    md5: str
    size: int

    @property
    def filename(self) -> str:
        return f"{self.variant}_2k_structured.csv"


ANNOTATIONS: tuple[AnnotationFile, ...] = (
    AnnotationFile(
        "openstack",
        "loghub",
        f"{_RAW}/logpai/loghub/{LOGHUB_COMMIT}/OpenStack/OpenStack_2k.log_structured.csv",
        "5731e895e74e0dd49cf394f2546fd787",
        719_703,
    ),
    AnnotationFile(
        "openstack",
        "corrected",
        f"{_RAW}/logpai/logparser/{LOGPARSER_COMMIT}/data/loghub_2k_corrected/OpenStack/"
        "OpenStack_2k.log_structured_corrected.csv",
        "0b1d53359e05be74e3651a58245fbc59",
        712_478,
    ),
    AnnotationFile(
        "bgl",
        "loghub",
        f"{_RAW}/logpai/loghub/{LOGHUB_COMMIT}/BGL/BGL_2k.log_structured.csv",
        "ab348318579d9d976e602f1c087f8ca8",
        425_129,
    ),
    AnnotationFile(
        "bgl",
        "corrected",
        f"{_RAW}/logpai/logparser/{LOGPARSER_COMMIT}/data/loghub_2k_corrected/BGL/"
        "BGL_2k.log_structured_corrected.csv",
        "f6dd89f6fa1e893587617110eeb698da",
        422_628,
    ),
)


def annotation_files(dataset_id: str) -> list[AnnotationFile]:
    return [a for a in ANNOTATIONS if a.dataset_id == dataset_id]


def annotation_dir(dataset_id: str, settings: Settings) -> Path:
    return settings.data_dir / "annotations" / dataset_id


def annotation_path(a: AnnotationFile, settings: Settings) -> Path:
    return annotation_dir(a.dataset_id, settings) / a.filename


def fetch_annotations(dataset_id: str, settings: Settings, *, client: httpx.Client | None = None) -> Path:
    """Download and verify the annotation files of one dataset; writes PROVENANCE.json."""
    files = annotation_files(dataset_id)
    if not files:
        raise KeyError(f"No template annotations registered for '{dataset_id}'")
    out = annotation_dir(dataset_id, settings)
    own = client is None
    client = client or httpx.Client(timeout=settings.download_timeout_s, headers={"User-Agent": "logpulse"})
    try:
        for a in files:
            download(
                a.url,
                annotation_path(a, settings),
                expected_md5=a.md5,
                expected_size=a.size,
                client=client,
                retries=settings.download_retries,
            )
    finally:
        if own:
            client.close()
    manifest = {
        "dataset_id": dataset_id,
        "fetched_at": datetime.now(UTC).isoformat(),
        "files": {
            a.filename: {
                "source": a.url,
                "md5": a.md5,
                "sha256": file_digest(annotation_path(a, settings), "sha256"),
            }
            for a in files
        },
    }
    (out / "PROVENANCE.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return out

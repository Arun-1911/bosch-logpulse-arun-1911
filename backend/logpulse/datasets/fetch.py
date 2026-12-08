"""Resumable, checksum-verified download and safe extraction of official dataset archives.

Zenodo connections are sometimes slow or drop mid-transfer, so downloads resume with HTTP Range
requests and are only accepted when size and the published MD5 both match.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import tarfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import httpx

from logpulse.config import Settings
from logpulse.datasets.registry import DatasetSpec

log = logging.getLogger(__name__)
CHUNK = 1 << 20


class FetchError(RuntimeError):
    pass


def file_digest(path: Path, algorithm: str = "md5") -> str:
    h = hashlib.new(algorithm)
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def download(
    url: str,
    dest: Path,
    *,
    expected_md5: str,
    expected_size: int,
    client: httpx.Client,
    retries: int = 8,
) -> Path:
    """Download ``url`` to ``dest``, resuming a partial ``dest.part`` and verifying size + MD5."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size == expected_size and file_digest(dest) == expected_md5:
        log.info("archive already present and verified: %s", dest)
        return dest
    part = dest.with_name(dest.name + ".part")
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        have = part.stat().st_size if part.exists() else 0
        if have >= expected_size:
            break
        headers = {"Range": f"bytes={have}-"} if have else {}
        try:
            with client.stream("GET", url, headers=headers, follow_redirects=True) as r:
                if r.status_code == 200 and have:
                    have = 0  # server ignored the range request: restart from scratch
                elif r.status_code not in (200, 206):
                    raise FetchError(f"HTTP {r.status_code} for {url}")
                with part.open("ab" if have else "wb") as f:
                    for chunk in r.iter_bytes(CHUNK):
                        f.write(chunk)
        except (httpx.HTTPError, FetchError) as exc:
            last_error = exc
            log.warning("download attempt %d/%d failed: %s", attempt, retries, exc)
    if not part.exists() or part.stat().st_size != expected_size:
        got = part.stat().st_size if part.exists() else 0
        raise FetchError(f"incomplete download of {url}: {got}/{expected_size} bytes ({last_error})")
    digest = file_digest(part)
    if digest != expected_md5:
        part.unlink()
        raise FetchError(f"MD5 mismatch for {url}: expected {expected_md5}, got {digest}")
    part.replace(dest)
    return dest


def _safe_target(base: Path, name: str) -> Path:
    target = (base / name).resolve()
    if base.resolve() not in target.parents and target != base.resolve():
        raise FetchError(f"refusing to extract outside target directory: {name}")
    return target


def extract(archive: Path, out_dir: Path, wanted: tuple[str, ...]) -> list[Path]:
    """Extract only the ``wanted`` file names (matched by base name) from a .zip or .tar.gz."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    remaining = set(wanted)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                base = Path(info.filename).name
                if base in remaining and not info.is_dir():
                    target = _safe_target(out_dir, base)
                    with z.open(info) as src, target.open("wb") as dst:
                        shutil.copyfileobj(src, dst, CHUNK)
                    written.append(target)
                    remaining.discard(base)
    elif archive.name.endswith((".tar.gz", ".tgz")):
        with tarfile.open(archive, "r:gz") as t:
            for member in t.getmembers():
                base = Path(member.name).name
                if base in remaining and member.isfile():
                    target = _safe_target(out_dir, base)
                    src = t.extractfile(member)
                    if src is None:
                        continue
                    with src, target.open("wb") as dst:
                        shutil.copyfileobj(src, dst, CHUNK)
                    written.append(target)
                    remaining.discard(base)
    else:
        raise FetchError(f"unsupported archive type: {archive.name}")
    if remaining:
        raise FetchError(f"archive {archive.name} is missing expected files: {sorted(remaining)}")
    return written


def raw_dataset_dir(spec: DatasetSpec, settings: Settings) -> Path:
    return settings.raw_dir / spec.dataset_id


def is_raw_available(spec: DatasetSpec, settings: Settings) -> bool:
    d = raw_dataset_dir(spec, settings)
    return all((d / f).is_file() for f in spec.expected_files)


def fetch_dataset(
    spec: DatasetSpec,
    settings: Settings,
    *,
    archive_path: Path | None = None,
    client: httpx.Client | None = None,
) -> Path:
    """Ensure the dataset's raw files exist under data/raw/<id>/ and write a provenance manifest.

    ``archive_path`` lets a reviewer supply an archive they downloaded manually; it is still verified.
    """
    out_dir = raw_dataset_dir(spec, settings)
    if archive_path is not None:
        archive = Path(archive_path)
        if file_digest(archive) != spec.archive_md5:
            raise FetchError(f"{archive} does not match the official MD5 {spec.archive_md5}")
    else:
        archive = settings.archive_dir / spec.archive_name
        own_client = client is None
        client = client or httpx.Client(
            timeout=settings.download_timeout_s, headers={"User-Agent": "logpulse"}
        )
        try:
            download(
                spec.url,
                archive,
                expected_md5=spec.archive_md5,
                expected_size=spec.archive_size,
                client=client,
                retries=settings.download_retries,
            )
        finally:
            if own_client:
                client.close()
    files = extract(archive, out_dir, spec.expected_files)
    manifest = {
        "dataset_id": spec.dataset_id,
        "source": spec.url,
        "archive": spec.archive_name,
        "archive_md5": spec.archive_md5,
        "fetched_at": datetime.now(UTC).isoformat(),
        "files": {p.name: {"bytes": p.stat().st_size, "sha256": file_digest(p, "sha256")} for p in files},
    }
    (out_dir / "PROVENANCE.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return out_dir

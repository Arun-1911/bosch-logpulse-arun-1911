import hashlib
import io
import json
import tarfile
import zipfile
from dataclasses import replace

import httpx
import pytest

from logpulse.datasets.fetch import FetchError, download, extract, fetch_dataset, is_raw_available
from logpulse.datasets.registry import OPENSTACK

pytestmark = pytest.mark.integration


def _server(payload: bytes, *, drop_first_after: int | None = None, ignore_range: bool = False):
    """Mock HTTP server with Range support that can cut the first response short."""
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        start = 0
        rng = request.headers.get("Range")
        if rng and not ignore_range:
            start = int(rng.split("=")[1].split("-")[0])
        body = payload[start:]
        if drop_first_after is not None and calls["n"] == 1:
            body = body[:drop_first_after]
        status = 206 if start else 200
        return httpx.Response(status, content=body)

    return httpx.Client(transport=httpx.MockTransport(handler)), calls


def test_download_resumes_after_dropped_connection(tmp_path):
    payload = bytes(range(256)) * 400
    client, calls = _server(payload, drop_first_after=10_000)
    md5 = hashlib.md5(payload).hexdigest()
    out = download(
        "https://x/a.zip", tmp_path / "a.zip", expected_md5=md5, expected_size=len(payload), client=client
    )
    assert out.read_bytes() == payload
    assert calls["n"] == 2  # first truncated, second resumed with Range


def test_download_restarts_when_server_ignores_range(tmp_path):
    payload = b"x" * 5000
    client, _ = _server(payload, drop_first_after=1000, ignore_range=True)
    out = download(
        "https://x/a",
        tmp_path / "a",
        expected_md5=hashlib.md5(payload).hexdigest(),
        expected_size=len(payload),
        client=client,
    )
    assert out.read_bytes() == payload


def test_download_rejects_md5_mismatch(tmp_path):
    payload = b"abc" * 100
    client, _ = _server(payload)
    with pytest.raises(FetchError, match="MD5 mismatch"):
        download(
            "https://x/a", tmp_path / "a", expected_md5="0" * 32, expected_size=len(payload), client=client
        )
    assert not (tmp_path / "a").exists()


def test_download_gives_up_after_retries(tmp_path):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    with pytest.raises(FetchError, match="incomplete"):
        download(
            "https://x/a", tmp_path / "a", expected_md5="0" * 32, expected_size=10, client=client, retries=2
        )


def _zip(path, files: dict[str, bytes]):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)


def _targz(path, files: dict[str, bytes]):
    with tarfile.open(path, "w:gz") as t:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))


def test_extract_zip_and_targz_select_only_wanted(tmp_path):
    _zip(tmp_path / "a.zip", {"dir/BGL.log": b"1", "README.md": b"r"})
    _targz(tmp_path / "b.tar.gz", {"x.log": b"2", "junk.bin": b"j"})
    assert [p.name for p in extract(tmp_path / "a.zip", tmp_path / "o1", ("BGL.log",))] == ["BGL.log"]
    assert [p.name for p in extract(tmp_path / "b.tar.gz", tmp_path / "o2", ("x.log",))] == ["x.log"]
    assert not (tmp_path / "o2" / "junk.bin").exists()


def test_extract_reports_missing_files(tmp_path):
    _zip(tmp_path / "a.zip", {"a.log": b"1"})
    with pytest.raises(FetchError, match="missing expected files"):
        extract(tmp_path / "a.zip", tmp_path / "o", ("a.log", "b.log"))


def test_extract_flattens_traversal_names(tmp_path):
    _zip(tmp_path / "evil.zip", {"../../evil.log": b"x"})
    written = extract(tmp_path / "evil.zip", tmp_path / "o", ("evil.log",))
    assert written[0].parent == (tmp_path / "o").resolve() or written[0].parent == tmp_path / "o"
    assert not (tmp_path.parent / "evil.log").exists()


def test_fetch_dataset_from_local_archive_writes_provenance(tmp_path, settings):
    files = {name: f"content of {name}\n".encode() for name in OPENSTACK.expected_files}
    archive = tmp_path / "OpenStack.tar.gz"
    _targz(archive, files)
    spec = replace(OPENSTACK, archive_md5=hashlib.md5(archive.read_bytes()).hexdigest())
    out = fetch_dataset(spec, settings, archive_path=archive)
    assert is_raw_available(spec, settings)
    manifest = json.loads((out / "PROVENANCE.json").read_text())
    assert set(manifest["files"]) == set(OPENSTACK.expected_files)
    assert manifest["archive_md5"] == spec.archive_md5


def test_fetch_dataset_rejects_unofficial_archive(tmp_path, settings):
    archive = tmp_path / "OpenStack.tar.gz"
    _targz(archive, {"x": b"y"})
    with pytest.raises(FetchError, match="official MD5"):
        fetch_dataset(OPENSTACK, settings, archive_path=archive)

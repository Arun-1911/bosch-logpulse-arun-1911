import pytest
from typer.testing import CliRunner

from logpulse.cli import app
from logpulse.config import get_settings
from tests.unit.test_bgl_parser import LINES

pytestmark = pytest.mark.integration
runner = CliRunner()


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "data"
    monkeypatch.setenv("LOGPULSE_DATA_DIR", str(d))
    get_settings.cache_clear()
    yield d
    get_settings.cache_clear()


def test_datasets_lists_missing_raw(data_dir):
    r = runner.invoke(app, ["datasets"])
    assert r.exit_code == 0
    assert "openstack" in r.output and "raw=missing" in r.output


def test_init_db_and_ingest(data_dir):
    assert runner.invoke(app, ["init-db"]).exit_code == 0
    (data_dir / "raw" / "bgl").mkdir(parents=True)
    (data_dir / "raw" / "bgl" / "BGL.log").write_text("\n".join(LINES) + "\n", encoding="utf-8")
    r = runner.invoke(app, ["ingest", "bgl"])
    assert r.exit_code == 0, r.output
    assert "7 lines -> events" in r.output and "malformed 1" in r.output


def test_ingest_without_raw_data_fails_cleanly(data_dir):
    r = runner.invoke(app, ["ingest", "openstack"])
    assert r.exit_code == 1
    assert "logpulse fetch" in r.output


def test_ingest_unknown_dataset(data_dir):
    r = runner.invoke(app, ["ingest", "hdfs"])
    assert r.exit_code == 1
    assert "Known datasets" in r.output


def test_fetch_rejects_unofficial_archive(data_dir, tmp_path):
    fake = tmp_path / "OpenStack.tar.gz"
    fake.write_bytes(b"not the real archive")
    r = runner.invoke(app, ["fetch", "openstack", "--archive", str(fake)])
    assert r.exit_code == 1
    assert "official MD5" in r.output

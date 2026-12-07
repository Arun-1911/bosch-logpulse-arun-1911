import pytest

from logpulse.datasets import DATASETS, get_spec


def test_approved_datasets_are_registered():
    assert set(DATASETS) == {"openstack", "bgl"}
    assert DATASETS["openstack"].role == "primary"
    assert DATASETS["bgl"].role == "secondary-validation"


def test_specs_point_at_official_zenodo_record():
    for spec in DATASETS.values():
        assert spec.url.startswith("https://zenodo.org/records/8196385/files/")
        assert len(spec.archive_md5) == 32
        assert spec.archive_size > 0
        assert spec.log_files


def test_get_spec_is_case_insensitive_and_errors_clearly():
    assert get_spec("OpenStack").dataset_id == "openstack"
    with pytest.raises(KeyError, match="Known datasets"):
        get_spec("hdfs")

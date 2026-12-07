import pytest
from pydantic import ValidationError

from logpulse.domain import EvidenceRef, Level, Recommendation, RiskAssessment, Severity, normalise_level


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("INFO", Level.INFO),
        ("info", Level.INFO),
        ("WARN", Level.WARNING),
        ("WARNING", Level.WARNING),
        ("SEVERE", Level.ERROR),
        ("FATAL", Level.CRITICAL),
        ("FAILURE", Level.CRITICAL),
        ("CRITICAL", Level.CRITICAL),
        (" ERROR ", Level.ERROR),
        ("combo", Level.UNKNOWN),
        (None, Level.UNKNOWN),
    ],
)
def test_normalise_level(raw, expected):
    assert normalise_level(raw) is expected


def test_recommendation_requires_evidence():
    with pytest.raises(ValidationError):
        Recommendation(
            recommendation_id="r1",
            dataset_id="openstack",
            kind="corrective",
            title="t",
            rationale="r",
            actions=["a"],
            triggered_by=[],
        )


def test_recommendation_with_evidence_is_valid():
    rec = Recommendation(
        recommendation_id="r1",
        dataset_id="openstack",
        kind="investigation",
        title="t",
        rationale="r",
        actions=["a"],
        triggered_by=[EvidenceRef(kind="anomaly", ref="a1", note="slow spawn")],
    )
    assert rec.triggered_by[0].ref == "a1"


@pytest.mark.parametrize("value", [-1, 100.5])
def test_risk_index_is_bounded(value):
    with pytest.raises(ValidationError):
        RiskAssessment(
            dataset_id="openstack",
            scope="component",
            scope_id="c",
            risk_index=value,
            level=Severity.LOW,
            drivers=[],
            evidence=[],
        )


def test_models_reject_unknown_fields():
    with pytest.raises(ValidationError):
        EvidenceRef(kind="event", ref="1", unexpected=True)


def test_evidence_kind_is_restricted():
    with pytest.raises(ValidationError):
        EvidenceRef(kind="rumour", ref="1")


def test_models_are_immutable():
    ref = EvidenceRef(kind="event", ref="1")
    with pytest.raises(ValidationError):
        ref.ref = "2"

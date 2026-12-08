import pytest

from logpulse.advisor.grounding import REFUSAL, check, cited_ids, is_refusal, tool_numbers
from logpulse.advisor.offline import route
from logpulse.advisor.tools import TOOLS, _clean
from logpulse.domain.models import Citation

OUT = [
    '{"events": 207820, "rate": 0.229, "lead_s": 1260, "p": 2.4e-238, "start": "2017-05-14 21:07:37", '
    '"s": "22.4-34.6 s against 13.1 s in INC-0003, T12, BGL-HW-1"}'
]
CITES = {
    cid: Citation(id=cid, kind=cid.split(":")[0], ref=cid.split(":", 1)[1], label="x", tool="t")
    for cid in ("incident:INC-0003", "anomaly:template_burst:2005-08-05T09:00:00")
}


def test_tool_numbers_read_ranges_whole_and_skip_ids():
    numbers, dates = tool_numbers(OUT)
    assert {22.4, 34.6, 13.1, 0.229, 207820.0, 2.4e-238} <= numbers
    assert not {3.0, 12.0, 22.0} & numbers  # no INC-0003 / T12 digits, no "22" cut out of "22.4"
    assert dates == {"2017-05-14 21:07:37"}


def test_grounded_answer_passes_with_rounding_percent_and_units():
    text = (
        "INC-0003 had 207,820 events [incident:INC-0003]; hit rate 23% (0.23), lead 21 min, p 2.4e-238, "
        "boot 22.4-34.6 s on 2017-05-14 [anomaly:template_burst:2005-08-05T09:00:00]."
    )
    g, valid = check(text, CITES, OUT)
    assert g.passed and g.cited == 2 and not g.unsupported_numbers
    assert [c.id for c in valid] == ["incident:INC-0003", "anomaly:template_burst:2005-08-05T09:00:00"]


@pytest.mark.parametrize(
    ("text", "invalid", "unsupported"),
    [
        ("There were 42 incidents [incident:INC-0003].", [], ["42"]),
        ("It took 22.5 s [incident:INC-0003].", [], ["22.5"]),
        ("It started on 2018-01-01 [incident:INC-0003].", [], ["2018-01-01"]),
        ("See [incident:INC-0099].", ["incident:INC-0099"], []),
    ],
)
def test_invented_numbers_dates_and_citations_fail(text, invalid, unsupported):
    g, _ = check(text, CITES, OUT)
    assert not g.passed and g.invalid_citations == invalid and g.unsupported_numbers == unsupported


def test_answer_without_citations_fails_unless_it_is_a_refusal():
    g, _ = check("Everything looks fine.", CITES, OUT)
    assert not g.passed and g.uncited
    g, _ = check(f"{REFUSAL}: no CPU metrics.", CITES, OUT)
    assert g.passed and not g.uncited
    assert is_refusal("I can’t answer that from the stored results: no.")


def test_cited_ids_keep_order_and_dedupe():
    assert cited_ids("a [incident:INC-1] b [hypothesis:INC-1/H2] c [incident:INC-1]") == [
        "incident:INC-1",
        "hypothesis:INC-1/H2",
    ]


@pytest.mark.parametrize(
    ("question", "dataset", "expected"),
    [
        ("What is the CPU usage?", "openstack", "unsupported_metric"),
        ("memory utilisation on the nodes", "bgl", "unsupported_metric"),
        ("How much memory did the servers use?", "bgl", "unsupported_metric"),
        ("How much RAM is free?", "openstack", "unsupported_metric"),
        ("How does this compare to BGL?", "openstack", "other_dataset"),
        ("Is OpenStack worse?", "bgl", "other_dataset"),
        ("Why did inc-3 happen?", "openstack", "incident"),
        ("What is the probability of failure?", "bgl", "probability"),
        ("How accurate is detection?", "bgl", "evaluation"),
        ("What should we do?", "openstack", "recommendations"),
        ("What is the risk next hour?", "bgl", "risk"),
        ('Which templates contain "interrupt"?', "bgl", "templates"),
        ("What caused it?", "openstack", "root_causes"),
        ("Show the worst incidents", "bgl", "incidents"),
        ("Any anomalies?", "bgl", "anomalies"),
        ("Give me an overview", "openstack", "summary"),
        ("What's the weather?", "openstack", "unknown"),
    ],
)
def test_offline_routing(question, dataset, expected):
    assert route(question, dataset) == expected


def test_tool_schemas_are_strict():
    for spec in TOOLS.values():
        s = spec.schema()
        schema = s["input_schema"]
        assert s["strict"] is True and schema["additionalProperties"] is False
        assert schema["required"] == list(schema["properties"])
    props = TOOLS["list_incidents"].schema()["input_schema"]["properties"]
    assert props["severity"]["type"] == ["string", "null"] and None in props["severity"]["enum"]
    assert "maximum 20" in props["limit"]["description"]


def test_clean_rounds_consistently():
    assert _clean({"a": 0.22912, "b": 2.4123e-238, "c": float("nan"), "d": [1.23456]}) == {
        "a": 0.229,
        "b": 2.4e-238,
        "c": None,
        "d": [1.235],
    }

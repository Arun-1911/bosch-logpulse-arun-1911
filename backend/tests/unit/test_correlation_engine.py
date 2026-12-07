import itertools
import random
from datetime import datetime, timedelta

from logpulse.correlation.context import Member, location_of
from logpulse.correlation.engine import group, link
from logpulse.domain.models import Anomaly, Severity

T0 = datetime(2017, 5, 14, 21, 0)


def member(aid, start_s, end_s, unit_type="session", service="nova-compute", **keys):
    a = Anomaly(
        anomaly_id=aid, dataset_id="d", detector="x", unit_type=unit_type, unit_id=aid,
        start_ts=T0 + timedelta(seconds=start_s), end_ts=T0 + timedelta(seconds=end_s),
        detected_at=T0 + timedelta(seconds=start_s), score=1, threshold=1, severity=Severity.LOW,
        title=aid, summary="", service=service, evidence=[],
    )  # fmt: skip
    return Member(a, **{k: set(v) for k, v in keys.items()})


def test_same_session_links_at_any_distance_and_says_nothing_else():
    a = member("a", 0, 10, sessions={"s1"}, requests={"r"})
    b = member("b", 9000, 9010, sessions={"s1"}, requests={"r"})
    assert link(a, b, 60) == ["same_session"]


def test_time_alone_never_links():
    a = member("a", 0, 10, unit_type="window", service=None)
    b = member("b", 5, 15, unit_type="window", service=None)
    assert link(a, b, 60) == []


def test_context_links_need_the_gap():
    a = member("a", 0, 10, unit_type="window", service=None, templates={"T1"}, locations={"R02-M1"})
    near = member("b", 70, 80, unit_type="window", service=None, templates={"T1"})
    far = member("c", 71, 80, unit_type="window", service=None, templates={"T1"})
    assert link(a, near, 60) == ["temporal_proximity", "shared_template"]
    assert link(a, far, 60) == []


def test_vm_builds_link_on_same_service_when_close():
    a = member("a", 0, 40, sessions={"s1"})
    b = member("b", 30, 70, sessions={"s2"})
    other = member("c", 30, 70, sessions={"s3"}, service="nova-api")
    assert link(a, b, 60) == ["temporal_proximity", "same_service"]
    assert link(a, other, 60) == []


def test_shared_request_links_different_sessions():
    a = member("a", 0, 10, sessions={"s1"}, requests={"r1"})
    b = member("b", 5000, 5010, sessions={"s2"}, requests={"r1"})
    assert link(a, b, 60) == ["same_request"]


def test_groups_are_connected_components_with_links():
    ms = [
        member("a", 0, 10, unit_type="window", service=None, templates={"T1"}),
        member("b", 50, 60, unit_type="window", service=None, templates={"T1", "T2"}),
        member("c", 100, 110, unit_type="window", service=None, templates={"T2"}),  # chained via b
        member("d", 500, 510, unit_type="window", service=None, templates={"T1"}),
    ]
    groups = group(ms, 60)
    assert [[m.anomaly.anomaly_id for m in g] for g, _ in groups] == [["a", "b", "c"], ["d"]]
    assert {(lk.source, lk.target) for lk in groups[0][1]} == {("a", "b"), ("b", "c")}
    assert groups[1][1] == []


def test_sweep_matches_brute_force():
    rnd = random.Random(3)
    ms = [
        member(
            f"m{i}", s := rnd.uniform(0, 3000), s + rnd.uniform(0, 200), unit_type="window", service=None,
            templates={f"T{rnd.randint(0, 6)}"}, locations={f"R{rnd.randint(0, 4)}"},
        )
        for i in range(120)
    ]  # fmt: skip
    got = {frozenset(m.anomaly.anomaly_id for m in g) for g, _ in group(ms, 60)}
    parent = {m.anomaly.anomaly_id: m.anomaly.anomaly_id for m in ms}

    def find(x):
        while parent[x] != x:
            x = parent[x]
        return x

    for a, b in itertools.combinations(ms, 2):
        if link(a, b, 60):
            parent[find(a.anomaly.anomaly_id)] = find(b.anomaly.anomaly_id)
    comps = {}
    for m in ms:
        comps.setdefault(find(m.anomaly.anomaly_id), set()).add(m.anomaly.anomaly_id)
    assert got == {frozenset(c) for c in comps.values()}


def test_bgl_location_is_rack_and_midplane():
    assert location_of("R02-M1-N0-C:J12-U11", 2) == "R02-M1"
    assert location_of(None, 2) is None

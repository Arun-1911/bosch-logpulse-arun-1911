"""Pure logic ported from Meghna Mandawra's Agents 3-5: rack grouping, risk tiers, first-failure family."""

from __future__ import annotations

from datetime import datetime, timedelta

from logpulse.correlation.context import Member
from logpulse.correlation.engine import rack_chain
from logpulse.domain.models import Anomaly, EvidenceRef, Severity
from logpulse.rca.categories import Thread, categorize, first_failure, is_dump
from logpulse.risk.tiers import Case, classify, escalated

T0 = datetime(2005, 11, 1, 10, 0)


def _alert(rack: str, start_min: int, minutes: int = 5) -> Member:
    s = T0 + timedelta(minutes=start_min)
    return Member(
        Anomaly(
            anomaly_id=f"rack_suspicious_errors:{rack}@{s.isoformat()}",
            dataset_id="bgl",
            detector="rack_suspicious_errors",
            unit_type="rack_window",
            unit_id=f"{rack}@{s.isoformat()}",
            start_ts=s,
            end_ts=s + timedelta(minutes=minutes),
            score=5.0,
            threshold=4.0,
            severity=Severity.HIGH,
            title="t",
            summary="s",
            service=rack,
            component=rack,
            detected_at=s + timedelta(minutes=5),
            evidence=[EvidenceRef(kind="metric", ref="z_max", note="5")],
        )
    )


def _ids(groups):
    return [sorted(m.anomaly.component for m in ms) for ms, _ in groups]


def test_rack_chain_joins_any_rack_within_the_gap_and_splits_after_it():
    ms = [_alert("R01", 0), _alert("R02", 30), _alert("R03", 95), _alert("R04", 200)]
    groups = rack_chain(ms, gap_s=3600, same_rack_s=3600)
    # R03 starts 60 min after R02 ends (35) -> joins; R04 starts 100 min after R03 ends -> new incident
    assert _ids(groups) == [["R01", "R02", "R03"], ["R04"]]
    assert all(lk.basis == ["time_chain"] for lk in groups[0][1]) and len(groups[0][1]) == 2


def test_rack_chain_chains_on_the_latest_end_not_the_last_start():
    ms = [_alert("R01", 0, minutes=120), _alert("R02", 10), _alert("R03", 150)]
    # R03 is 135 min after R02 ends but only 30 min after R01's long alert ends
    assert _ids(rack_chain(ms, 3600, 3600)) == [["R01", "R02", "R03"]]


def test_rack_chain_same_rack_rule_links_beyond_the_any_rack_gap():
    ms = [_alert("R01", 0), _alert("R01", 50)]
    groups = rack_chain(ms, gap_s=600, same_rack_s=3600)
    assert _ids(groups) == [["R01", "R01"]] and groups[0][1][0].basis == ["same_rack"]


def _case(i: str, start_min: int, racks: list[tuple[int, str]], dur: int = 10, lines=()) -> Case:
    s = T0 + timedelta(minutes=start_min)
    return Case(
        i,
        s,
        s + timedelta(minutes=dur),
        [(s + timedelta(minutes=m), r) for m, r in racks],
        [(s + timedelta(seconds=sec), r, c) for sec, r, c in lines],
    )


def test_tier_matrix_impact_and_hints():
    cases = [
        _case("A", 0, [(0, "R01")], lines=[(1, "R01", "KERNEL")]),  # single, no hint -> Low
        _case("B", 600, [(0, "R02"), (0, "R03")], lines=[(1, "R02", "APP"), (1.5, "R03", "APP")]),  # tie
        _case("C", 1200, [(0, f"R{i:02d}") for i in range(10, 18)]),  # 8 racks, no hint -> Med
    ]
    t = {x.incident_id: x for x in classify(cases)}
    assert (t["A"].tier, t["A"].impact, t["A"].failure_type) == ("Low", "single", "system/hardware")
    assert (t["B"].tier, t["B"].impact, t["B"].failure_type) == ("Med", "multi", "application/job")
    assert "same second" in t["B"].hints[0]
    assert (t["C"].tier, t["C"].impact) == ("Med", "wide")


def test_recent_incident_on_the_same_rack_is_a_hint_only_once_it_has_ended():
    early = _case("A", 0, [(0, "R01")], dur=30)
    again = _case("B", 60, [(0, "R01")])
    ongoing = _case("C", 10, [(0, "R01")])  # A has not ended by C's decision time
    t = {x.incident_id: x for x in classify([early, again, ongoing])}
    assert t["B"].tier == "Med" and "already had an incident" in t["B"].hints[0]
    assert t["C"].tier == "Low" and t["C"].earlier_same_tier == 0


def test_tier_rises_when_more_racks_join_and_outcome_is_unlabelled():
    c = _case("A", 0, [(0, "R01")] + [(20 + i, f"R{i + 2:02d}") for i in range(7)], dur=40)
    (t,) = classify([c])
    assert (t.tier, t.tier_now) == ("Low", "Med") and t.upgraded_at == c.start + timedelta(minutes=31)
    assert escalated(c) and t.escalated


def _thread(tid: str, text: str, lines: int, minute: int) -> Thread:
    return Thread(tid, text, lines, 1, T0 + timedelta(minutes=minute), int(minute))


def test_message_families_follow_declared_order():
    assert categorize("external input interrupt (unit=<*>) uncorrectable torus error").id == "interconnect"
    assert categorize("data TLB error interrupt").id == "memory_cpu"
    assert categorize("rts panic! - stopping execution").id == "job_abort"
    assert is_dump("8:01bb0800 9:00000028 <*>") and categorize("<*> <*> 0x0000").id == "crash_dump"
    assert categorize("something nobody has seen").id == "unknown"


def test_first_failure_is_the_earliest_cause_unless_hardware_precedes_the_symptom():
    abort = _thread("T1", "rts panic! - stopping execution", 50, 2)
    ctrl = _thread("T2", "idoproxy communication failure", 5, 1)
    fam, main = first_failure([abort, ctrl])
    assert fam.id == "control_network" and main[0].template_id == "T2"
    tlb = _thread("T3", "data TLB error interrupt", 3, 1.5)
    fam, _ = first_failure([abort, ctrl, tlb])
    assert fam.id == "memory_cpu"  # a memory/CPU line before the first job abort wins


def test_first_failure_prefers_a_cause_over_dumps_and_unknown_lines():
    dump = _thread("T9", "<*> <*> 0x0000", 400, 0)
    other = _thread("T8", "something nobody has seen", 300, 0)
    fam, _ = first_failure([dump, other, _thread("T1", "rts panic! - stopping execution", 2, 5)])
    assert fam.id == "job_abort"
    assert first_failure([dump])[0].id == "crash_dump" and first_failure([]) is None


def test_truncated_graph_never_links_to_a_dropped_anomaly():
    from dataclasses import replace

    from logpulse.correlation.config import DEFAULT
    from logpulse.correlation.graph import build_graph
    from logpulse.correlation.pipeline import build_incidents

    ms = [_alert(f"R{i:02d}", i) for i in range(6)]
    groups = rack_chain(ms, 3600, 3600)
    (inc,) = build_incidents("bgl", groups, 3600)
    g = build_graph(None, "bgl", inc, groups[0][0], groups[0][1], replace(DEFAULT, graph_max_nodes=4))
    ids = {n.id for n in g.nodes}
    assert g.truncated and len(ids) == 4
    assert all(e.source in ids and e.target in ids for e in g.edges)


def test_rack_incident_title_caps_the_simultaneous_origin_list():
    from logpulse.correlation.pipeline import build_incidents

    ms = [_alert(f"R{i:02d}", 0) for i in range(10)] + [_alert("R99", 5)]
    (inc,) = build_incidents("bgl", rack_chain(ms, 3600, 3600), 3600)
    assert "simultaneous on 10 racks: R00, R01, R02, R03 …" in inc.title
    assert "R09" not in inc.title
    (alone,) = build_incidents("bgl", rack_chain(ms[:3], 3600, 3600), 3600)
    assert alone.title == "Suspicious errors on 3 racks: R00, R01, R02 (all at the same minute)"


def test_long_rack_lists_in_hints_are_cut_to_a_count():
    from logpulse.risk.tiers import _some

    assert _some(["R01", "R02"]) == "R01, R02"
    assert _some([f"R{i:02d}" for i in range(64)]) == "R00, R01, R02, R03 and 60 more"

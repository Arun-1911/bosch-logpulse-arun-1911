from dataclasses import replace
from datetime import datetime, timedelta

import numpy as np
import pytest

from logpulse.detection.config import DEFAULT as DETECTION
from logpulse.detection.lifecycle import Lifecycle, expanding
from logpulse.domain.models import EvidenceRef, Hypothesis, RootCauseAnalysis
from logpulse.rca import engine
from logpulse.rca.config import DEFAULT
from logpulse.recommend.engine import recommend, rules_for
from logpulse.recommend.playbook import PLAYBOOK_HASH, RULES

T0 = datetime(2017, 5, 14, 19, 0)


def counts(n=200, seed=3):
    rng = np.random.default_rng(seed)
    c = rng.poisson(5, size=(n, 4)).astype(np.int64)
    c[:, 3] = 0  # T3 never seen before the incident
    return c


def test_window_bins_overlap_and_exclusive_end():
    bins = [T0 + timedelta(minutes=k) for k in range(10)]
    assert engine.window_bins(bins, 60, T0 + timedelta(minutes=2, seconds=30), T0 + timedelta(minutes=4)) == (
        2,
        3,
    )
    assert engine.window_bins(bins, 60, T0 + timedelta(minutes=2), T0 + timedelta(minutes=2, seconds=5)) == (
        2,
        2,
    )
    assert engine.window_bins(bins, 60, T0 + timedelta(hours=1), T0 + timedelta(hours=2)) is None


def test_planted_burst_and_new_template_are_found_and_steady_ones_are_not():
    c = counts()
    c[150:152, 1] += 60  # burst of T1
    c[150:152, 3] = 4  # T3 appears for the first time
    tests, tested = engine.template_tests(c, ["T0", "T1", "T2", "T3"], 150, 151, DEFAULT)
    assert tested == 4
    assert {t.template_id for t in tests} == {"T1", "T3"}
    t3 = next(t for t in tests if t.template_id == "T3")
    assert t3.new and t3.count == 8 and t3.expected == pytest.approx(0.2)
    for t in tests:  # Bonferroni over the 4 templates tested
        assert t.p_adj == pytest.approx(min(1.0, t.p * 4))


def test_template_tests_need_history_and_ignore_the_future():
    c = counts()
    c[150:152, 1] += 60
    assert engine.template_tests(c, ["T0", "T1", "T2", "T3"], DEFAULT.min_history_bins - 1, 30, DEFAULT) == (
        [],
        0,
    )
    before, _ = engine.template_tests(c, ["T0", "T1", "T2", "T3"], 150, 151, DEFAULT)
    c[152:, :] = 999  # anything after the incident must not matter
    after, _ = engine.template_tests(c, ["T0", "T1", "T2", "T3"], 150, 151, DEFAULT)
    assert before == after


def test_support_grading():
    assert engine.support_of(1e-7, 10, DEFAULT) == "strong"
    assert engine.support_of(1e-7, 3, DEFAULT) == "moderate"  # too few lines for strong
    assert engine.support_of(1e-4, None, DEFAULT) == "moderate"
    assert engine.support_of(0.005, None, DEFAULT) == "weak"
    assert engine.support_of(0.05, None, DEFAULT) == "not_supported"
    assert engine.score_of(0.0) == 300.0


def lifecycle(i: int, boot: float = 13.0, gap: float = 0.0) -> Lifecycle:
    t = T0 + timedelta(seconds=60 * i)
    ms = {
        "claim_start": t,
        "claim_done": t + timedelta(seconds=0.04),
        "image": t + timedelta(seconds=0.6),
        "vm_started": t + timedelta(seconds=0.6 + boot + (i % 3) * 0.2),
        "spawned": t + timedelta(seconds=6.6 + boot),
        "built": t + timedelta(seconds=6.7 + boot + gap),
    }
    lc = Lifecycle(instance=f"vm{i:03d}", segment="s", start_ts=t, first_seq=i * 10)
    lc.milestones = {k: (v, i * 10 + n) for n, (k, v) in enumerate(ms.items())}
    return lc


def test_phase_tests_localise_the_slow_phase_with_earlier_builds_only():
    lcs = [lifecycle(i, boot=40.0 if i == 80 else 13.0) for i in range(120)]
    last = lcs[-1].end_ts
    tests = engine.phase_tests(lcs, {"vm080"}, expanding(DETECTION), last)
    by_phase = {t.phase: t for t in tests}
    assert set(by_phase) == {"claim", "prepare", "boot", "spawn"}
    assert by_phase["boot"].over and by_phase["boot"].z > 10
    assert not any(by_phase[p].over for p in ("claim", "prepare", "spawn"))
    assert by_phase["boot"].baseline_n == 80  # exactly the builds that finished before it started
    # a later slow build does not change the earlier one's test
    lcs2 = lcs[:100] + [lifecycle(i, boot=90.0) for i in range(100, 120)]
    again = {t.phase: t for t in engine.phase_tests(lcs2, {"vm080"}, expanding(DETECTION), last)}
    assert again["boot"] == by_phase["boot"]


def test_contention_compares_with_earlier_builds():
    lcs = [lifecycle(i) for i in range(60)]
    lcs.append(lifecycle(60, boot=200.0))  # long build overlapping the next few
    lcs += [lifecycle(i) for i in range(61, 65)]
    conc = engine.concurrency(lcs)
    assert conc["vm000"] == 0 and conc["vm060"] == 3  # 206 s long: vm061-vm063 start inside it
    c = engine.contention_test(lcs, conc, "vm060")
    assert c.concurrent == 3 and c.baseline_median == 0 and c.p == pytest.approx(1 / 61)


def hyp(
    hid,
    kind="unusual_template",
    p=1e-8,
    first=None,
    support=None,
    subject="T1",
    detail="",
    component="KERNEL",
):
    return Hypothesis(
        hypothesis_id=hid,
        rank=None,
        kind=kind,
        statement=f"statement {hid}",
        subject=subject,
        detail=detail,
        component=component,
        support=support or engine.support_of(p, 10, DEFAULT),
        p_value=p,
        score=engine.score_of(p) if p is not None else None,
        first_seen=first,
        metrics={"count": 10.0, "expected": 0.5},
        evidence=[EvidenceRef(kind="template", ref=subject, note="x")],
    )


def test_rank_puts_gaps_first_breaks_ties_by_time_and_separates_rejected():
    hs = [
        hyp("H1", p=1e-300, first=T0 + timedelta(minutes=5)),
        hyp("H2", p=1e-300, first=T0),
        hyp("H3", kind="collection_gap", p=None, support="strong", subject="vm1"),
        hyp("H4", p=0.5),
    ]
    ranked, considered = engine.rank(hs, DEFAULT)
    assert [h.hypothesis_id for h in ranked] == ["H3", "H2", "H1"]
    assert [h.rank for h in ranked] == [1, 2, 3]
    assert [h.hypothesis_id for h in considered] == ["H4"]
    assert sum(h.weight for h in ranked if h.weight is not None) == pytest.approx(1.0)
    assert ranked[1].earliest and not ranked[2].earliest
    only, _ = engine.rank([hyp("H9", first=T0)], DEFAULT)
    assert not only[0].earliest  # "earliest" needs something to be earlier than


@pytest.mark.parametrize(
    ("ds", "h", "family"),
    [
        (
            "openstack",
            hyp("H", kind="phase_delay", subject="boot", detail="'Creating image' to ..."),
            "OS-BOOT",
        ),
        ("openstack", hyp("H", kind="collection_gap", subject="vm1"), "GAP"),
        ("bgl", hyp("H", subject="T5", detail="data storage interrupt"), "BGL-HW"),
        ("bgl", hyp("H", subject="T6", detail="<*> torus receiver z+ input pipe error(s)"), "BGL-NET"),
        (
            "bgl",
            hyp("H", subject="T7", detail="ciod: failed to read message prefix on control stream"),
            "BGL-IO",
        ),
        ("bgl", hyp("H", subject="T8", detail="something nobody wrote a rule for"), "GEN"),
    ],
)
def test_playbook_picks_one_family(ds, h, family):
    rules = rules_for(h, ds)
    assert rules and {r.playbook_id.rsplit("-", 1)[0] for r in rules} == {family}


def analysis(hyps, severity="critical"):
    ranked, considered = engine.rank(hyps, DEFAULT)
    return RootCauseAnalysis(
        incident_id="INC-0001",
        dataset_id="openstack",
        start_ts=T0,
        end_ts=T0 + timedelta(minutes=2),
        severity=severity,
        title="t",
        summary="s",
        explained=True,
        hypotheses=ranked,
        considered=considered,
        templates_tested=3,
        baseline_bins=50,
        caveats=[],
    )


def test_recommendations_cite_evidence_and_fill_in_facts():
    boot = hyp("H1", kind="phase_delay", subject="boot", detail="span", component="nova.virt.libvirt.driver")
    boot = boot.model_copy(
        update={
            "metrics": {
                "observed_s_min": 22.4,
                "observed_s_max": 34.6,
                "median_s": 13.1,
                "threshold_s": 15.4,
            },
            "evidence": [EvidenceRef(kind="session", ref="544fd51c-4edc", note="boot took 34.6 s")],
        }
    )
    recs = recommend(analysis([boot]), DEFAULT)
    assert [r.playbook_id for r in recs] == ["OS-BOOT-1", "OS-BOOT-2"]
    first = recs[0]
    assert first.priority == "high" and first.hypothesis_id == "H1" and first.incident_id == "INC-0001"
    assert {e.kind for e in first.triggered_by} == {"incident", "session"}
    assert "544fd51c: 22.4-34.6 s against a typical 13.1 s" in first.actions[0]
    assert not any("n/a" in a for r in recs for a in r.actions)


def test_gap_recommendation_comes_first_and_is_high_priority():
    gap = hyp("H1", kind="collection_gap", p=None, support="strong", subject="vm1")
    gap = gap.model_copy(update={"metrics": {"gap_s": 31852.0}, "detail": "06:25 to 15:15"})
    recs = recommend(analysis([hyp("H2", p=1e-4), gap], severity="low"), DEFAULT)
    assert recs[0].playbook_id == "GAP-1" and recs[0].priority == "high"
    assert "31852 s silence (06:25 to 15:15)" in recs[0].actions[0]


def test_playbook_ids_are_unique_and_hashed():
    ids = [r.playbook_id for r in RULES]
    assert len(ids) == len(set(ids))
    assert len(PLAYBOOK_HASH) == 12
    assert replace(DEFAULT, min_count=4).config_hash != DEFAULT.config_hash


def test_evaluation_tie_breaks_are_deterministic_and_conservative():
    from collections import Counter

    from logpulse.evaluation.rca import UNLABELLED, points_at

    # Equal counts: the alphabetically first category wins, whatever the insertion order.
    assert points_at("t", {"t": Counter({"KERNMC": 3, "KERNDTLB": 3})}) == "KERNDTLB"
    assert points_at("t", {"t": Counter({"KERNDTLB": 3, "KERNMC": 3})}) == "KERNDTLB"
    # A tie with unlabelled lines is not a majority, so the pick points nowhere.
    assert points_at("t", {"t": Counter({UNLABELLED: 2, "KERNDTLB": 2})}) is None
    assert points_at("t", {"t": Counter({UNLABELLED: 1, "KERNDTLB": 2})}) == "KERNDTLB"

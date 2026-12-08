from datetime import datetime, timedelta

from logpulse.advisor.offline import route
from logpulse.correlation.timeline import MAX_ALERTS, build_timeline
from logpulse.domain.models import Anomaly, EvidenceRef, Incident, IncidentRecovery, Severity
from logpulse.recovery.config import RecoveryConfig
from logpulse.recovery.estimate import Past, estimate

T0 = datetime(2005, 11, 1)


def _past(iid: str, kind: str, start_min: int, dur_min: float) -> Past:
    s = T0 + timedelta(minutes=start_min)
    return Past(iid, kind, s + timedelta(minutes=5), s, s + timedelta(minutes=dur_min))


def test_estimate_uses_only_incidents_that_ended_before_the_first_alert():
    cases = [_past(f"A{i}", "hw", i * 100, 10 + i) for i in range(5)]
    ongoing = _past("LONG", "hw", 450, 600)  # starts before X but has not ended by X's first alert
    x = _past("X", "hw", 520, 7)
    est = {e.incident_id: e for e in estimate([*cases, ongoing, x])}
    assert est["X"].basis == "same kind" and est["X"].earlier == 5
    assert est["X"].median_min == 12 and est["X"].p25_min == 11 and est["X"].p75_min == 13
    assert "LONG" not in est["X"].earlier_ids and est["X"].actual_min == 7


def test_estimate_falls_back_to_all_earlier_then_to_no_estimate():
    cfg = RecoveryConfig(min_earlier=3, long_min=30)
    cases = [_past("A", "hw", 0, 40), _past("B", "net", 100, 10), _past("C", "net", 200, 20)]
    later = _past("D", "hw", 300, 5)
    est = {e.incident_id: e for e in estimate([*cases, later], cfg)}
    assert est["D"].basis == "all earlier incidents" and est["D"].earlier == 3 and est["D"].median_min == 20
    assert est["D"].long_earlier == 1
    assert est["A"].basis == "not enough history" and est["A"].median_min is None


def test_estimate_does_not_change_when_later_incidents_are_added():
    base = [_past(f"A{i}", "hw", i * 100, 5 * (i + 1)) for i in range(7)]
    first = {e.incident_id: e for e in estimate(base)}
    more = {e.incident_id: e for e in estimate([*base, _past("Z", "hw", 900, 999)])}
    assert all(first[k] == more[k] for k in first)


def _anomaly(i: int, start: datetime) -> Anomaly:
    return Anomaly(
        anomaly_id=f"a:{i}",
        dataset_id="bgl",
        detector="rack_suspicious_errors",
        unit_type="rack_window",
        unit_id=f"R{i:02d}",
        start_ts=start,
        end_ts=start + timedelta(minutes=5),
        score=5.0,
        threshold=4.0,
        severity=Severity.HIGH,
        title=f"Suspicious errors on rack R{i:02d}",
        summary="s",
        service=None,
        component=f"R{i:02d}",
        detected_at=start + timedelta(minutes=5),
        evidence=[],
    )


def test_timeline_orders_events_caps_alerts_and_marks_when_each_was_known():
    alerts = [_anomaly(i, T0 + timedelta(minutes=5 * i)) for i in range(MAX_ALERTS + 3)]
    inc = Incident(
        incident_id="INC-0007",
        dataset_id="bgl",
        start_ts=T0,
        end_ts=alerts[-1].end_ts,
        detected_at=alerts[0].detected_at,
        severity=Severity.HIGH,
        title="t",
        summary="s",
        anomaly_ids=[a.anomaly_id for a in alerts],
        services=[],
        components=[],
        correlation_basis=[],
        evidence=[EvidenceRef(kind="anomaly", ref="a:0", note="")],
        links=[],
    )
    rec = IncidentRecovery(
        incident_id="INC-0007",
        decided_at=inc.detected_at,
        kind="first_failure:memory_cpu",
        basis="same kind",
        earlier=6,
        median_min=10.0,
        p25_min=5.0,
        p75_min=15.0,
        long_earlier=1,
        actual_min=75.0,
        evidence=[EvidenceRef(kind="incident", ref="INC-0007", note="")],
    )
    tl = build_timeline(inc, list(reversed(alerts)), None, None, rec)
    kinds = [e.kind for e in tl.events]
    assert kinds[0] == "incident_start" and kinds[-1] == "incident_end"
    assert kinds.count("alert") == MAX_ALERTS and kinds.count("alerts_collapsed") == 1
    assert [e.ts for e in tl.events] == sorted(e.ts for e in tl.events)
    clear = next(e for e in tl.events if e.kind == "expected_clear")
    assert clear.known_at == inc.detected_at and clear.ts == inc.detected_at + timedelta(minutes=10)
    first_alert = next(e for e in tl.events if e.kind == "alert")
    assert first_alert.known_at == alerts[0].detected_at  # shown in a replay only once it was raised


def test_recovery_questions_route_to_the_estimate_or_its_evaluation():
    assert route("How long do incidents take to recover?", "bgl") == "recovery"
    assert route("What is the expected time to clear?", "openstack") == "recovery"
    assert route("How long will INC-0050 take to clear?", "bgl") == "incident"
    assert route("How accurate is the recovery time?", "bgl") == "evaluation"
    assert route("What should we do?", "openstack") == "recommendations"

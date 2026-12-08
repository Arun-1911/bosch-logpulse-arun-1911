"""Deterministic advisor: routes a question to the same tools the Claude agent uses and composes the
answer from their results only. Same question + same stored results = same answer.

It understands a fixed set of question types (listed in ``CAPABILITIES``); anything else is refused
rather than guessed. Every sentence that states a fact carries the citation of the item it came from.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from logpulse.advisor.grounding import REFUSAL
from logpulse.advisor.tools import Toolbox

CAPABILITIES = (
    "a summary of the dataset; the most severe incidents; one incident in detail (name it, e.g. INC-0003); "
    "root causes; recommendations; risk and early warnings; how long incidents take to clear; anomalies; "
    "log templates (put the text in quotes); and how accurate each analysis is"
)
_OTHER_DATASET = {
    "openstack": re.compile(r"\b(bgl|blue\s?gene)\b"),
    "bgl": re.compile(r"\b(openstack|nova)\b"),
}
_RESOURCE = re.compile(
    r"\bcpu\b|\bhow much (memory|ram|disk|bandwidth)\b"
    r"|\b(memory|ram|disk|network)\b.{0,40}\b(usage|use|used|utili[sz]ation|load|consumption|throughput)\b"
)
_INCIDENT_ID = re.compile(r"\binc-?(\d{1,6})\b", re.I)
_QUOTED = re.compile(r"[\"'‘’“”]([^\"'‘’“”]{2,100})[\"'‘’“”]")


def _refuse(reason: str) -> str:
    return f"{REFUSAL}: {reason}"


def _rate(r: dict | None) -> str:
    if not r or r.get("value") is None:
        return "n/a"
    text = f"{r['k']}/{r['n']} = {r['value']:.2f}"
    if r.get("ci95"):
        text += f" [{r['ci95'][0]:.2f}-{r['ci95'][1]:.2f}]"
    return text


def _p(p: float | None) -> str:
    return "n/a" if p is None else f"{p:.2g}"


def _date(ts: str | None) -> str:
    return (ts or "?")[:10]


def _error(data: dict) -> str | None:
    return data.get("error")


# --- composers ------------------------------------------------------------------------------------


def _summary(tb: Toolbox, _: str) -> str:
    s = tb.call("dataset_summary")
    if err := _error(s):
        return _refuse(err)
    logs = s["logs"]
    lines = [
        f"{s['dataset']}: {logs['events']:,} log lines from {_date(logs['first_event'])} to "
        f"{_date(logs['last_event'])}, {logs['error_or_critical_share'] * 100:.1f}% at ERROR or CRITICAL "
        f"level, {logs['templates']:,} templates [{logs['cite']}]."
    ]
    det = s["detection"]
    if isinstance(det, dict):
        found = [d for d in det["detectors"] if not d["is_baseline"]]
        parts = ", ".join(f"{d['detector']} {d['anomalies']}" for d in found)
        lines.append(f"Anomalies by detector (baselines excluded): {parts} [{det['cite']}].")
    inc = s["incidents"]
    if isinstance(inc, dict):
        sev = ", ".join(f"{n} {k}" for k, n in sorted(inc["by_severity"].items(), key=lambda x: _SEV[x[0]]))
        lines.append(f"They are grouped into {inc['incidents']} incidents ({sev}) [{inc['cite']}].")
    rca = s["root_cause"]
    if isinstance(rca, dict):
        lines.append(
            f"Root-cause analysis finds a strongly or moderately supported explanation for "
            f"{rca['explained']} of {rca['incidents_analysed']} incidents [{rca['cite']}]."
        )
    top = tb.call("list_incidents", {"limit": 3})
    if not _error(top) and top["incidents"]:
        lines.append("Most severe incidents:")
        lines += [_incident_line(i) for i in top["incidents"]]
    return "\n".join(lines)


_SEV = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _incident_line(i: dict) -> str:
    text = f"- {i['incident_id']} {i['title']} ({i['severity']}, {_date(i['start'])}) [{i['cite']}]"
    rc = i["root_cause"]
    if isinstance(rc, dict):
        text += f": {rc['statement']} ({rc['support']} support) [{rc['cite']}]"
    else:
        text += f": {rc}"
    return text


def _incidents(tb: Toolbox, q: str) -> str:
    severity = next((s for s in _SEV if s in q), None)
    data = tb.call("list_incidents", {"severity": severity, "limit": 5})
    if err := _error(data):
        return _refuse(err)
    if not data["incidents"]:
        return _refuse(f"there are no {severity or ''} incidents in this dataset")
    head = f"{data['matching_incidents']} {severity + ' ' if severity else ''}incidents; the most severe:"
    return "\n".join([head, *(_incident_line(i) for i in data["incidents"])])


def _root_causes(tb: Toolbox, _: str) -> str:
    s = tb.call("dataset_summary")
    data = tb.call("list_incidents", {"explained_only": True, "limit": 5})
    if err := _error(data) or _error(s):
        return _refuse(err)
    rca = s["root_cause"]
    if not isinstance(rca, dict):
        return _refuse(f"root causes have not been analysed. Run: logpulse rca {tb.dataset_id}")
    lines = [
        f"{rca['explained']} of {rca['incidents_analysed']} incidents have a strongly or moderately "
        f"supported hypothesis [{rca['cite']}]; the rest are unexplained by the logs. Most severe explained "
        "incidents and their first-ranked hypothesis:",
        *(_incident_line(i) for i in data["incidents"]),
        "Hypotheses are associations in the logs ranked by how unusual they are; they show where to look "
        "first, not a proven cause. Ask about one incident (e.g. INC-0003) for the alternatives that were "
        "ruled out.",
    ]
    return "\n".join(lines)


def _clear_line(c: dict) -> str:
    if c["median_min"] is None:
        n = c["earlier_incidents"]
        had = "no earlier incident had" if n == 0 else f"only {n} earlier incidents had"
        return (
            f"Expected time to clear: no estimate; {had} ended when it began. This one lasted "
            f"{c['this_incident_lasted_min']:g} min."
        )
    lo, hi = c["middle_half_min"]
    ex = " ".join(f"[{x}]" for x in c["earlier_examples"])
    return (
        f"Expected time to clear: earlier incidents ({c['basis']}, {c['earlier_incidents']}) lasted a median "
        f"of {c['median_min']:g} min, middle half {lo:g}-{hi:g} min; "
        f"{c['earlier_lasting_at_least_long_threshold']} of them lasted "
        f"{c['long_threshold_min']} min or more "
        f"{ex}. This one lasted "
        f"{c['this_incident_lasted_min']:g} min. That is how long earlier incidents lasted, not a promise."
    ).replace("  ", " ")


def _incident(tb: Toolbox, q: str) -> str:
    m = _INCIDENT_ID.search(q)
    assert m is not None
    iid = f"INC-{int(m.group(1)):04d}"
    d = tb.call("get_incident", {"incident_id": iid})
    if err := _error(d):
        return _refuse(err)
    inc = d["incident"]
    rc = d["root_cause"]
    lines = [f"{iid} {inc['title']} ({inc['severity']}), {inc['start']} to {inc['end']} [{inc['cite']}]."]
    top = rc["hypotheses"][0] if isinstance(rc, dict) and rc["hypotheses"] else None
    if isinstance(rc, str):
        lines.append(f"Root cause: {rc}.")
    elif top is not None:
        lines.append(
            f"Answer: the first place to look is {top['statement']} ({top['support']} support) "
            f"[{top['cite']}]."
        )
    else:
        lines.append(
            "Answer: no root-cause hypothesis is supported by the logs; the incident is unexplained."
        )
    if t := d.get("risk_tier"):
        lines.append(
            f"Risk tier: {t['tier']}, decided at {t['decided_at']} ({'; '.join(t['reasons'][:2])}); "
            f"owner {t['owner']}; {t['meaning']} [{t['cite']}]."
        )
    if c := d.get("time_to_clear"):
        lines.append(_clear_line(c))
    lines.append(
        f"Why: it groups {d['anomalies_total']} anomalies, linked by "
        f"{', '.join(inc['grouped_by']) or 'nothing (one anomaly)'}:"
    )
    lines += [f"- {a['title']} ({a['detector']}, {a['severity']}) [{a['cite']}]" for a in d["anomalies"][:3]]
    if isinstance(rc, str):
        return "\n".join(lines)
    if rc["hypotheses"]:
        lines.append("Ranked root-cause hypotheses:")
        for h in rc["hypotheses"]:
            ev = " ".join(f"[{e['cite']}]" for e in h["evidence"])
            p = "" if h["p_value"] is None else f", p {_p(h['p_value'])}"
            text = f"{h['rank']}. {h['statement']} ({h['support']} support{p}) [{h['cite']}] {ev}"
            lines.append(text.rstrip())
    if rc["ruled_out"]:
        lines.append("Checked and ruled out:")
        lines += [f"- {h['statement']} [{h['cite']}]" for h in rc["ruled_out"][:4]]
    recs = d.get("recommendations") or []
    if recs:
        lines.append("What to do:")
        lines += [
            f"- {r['title']} ({r['priority']} priority, {r['kind']}): {r['actions'][0]} [{r['cite']}]"
            for r in recs
        ]
    lines.append(rc["meaning"])
    return "\n".join(lines)


def _recommendations(tb: Toolbox, _: str) -> str:
    d = tb.call("get_recommendations")
    if err := _error(d):
        return _refuse(err)
    if not d["rules"]:
        return _refuse("no incident has a supported hypothesis that a playbook rule acts on")
    lines = ["Recommendations, by playbook rule (highest priority first):"]
    for r in d["rules"]:
        lines.append(
            f"- {r['title']} ({r['priority']} priority, {r['kind']}, {r['incidents']} incidents, rule "
            f"{r['playbook_id']}) [{r['cite']}]: {r['example_actions'][0]}"
        )
    lines.append(d["note"])
    return "\n".join(lines)


def _risk(tb: Toolbox, _: str, prefix: str = "") -> str:
    d = tb.call("get_risk")
    if err := _error(d):
        return _refuse(err)
    run = d["run"]
    lines = [prefix] if prefix else []
    lines.append(
        f"Method: {run['method']} Target: {run['target']} It issued {run['warnings']:,} warnings in "
        f"{run['forecasts']:,} scored forecasts [{run['cite']}]."
    )
    lines.append(d["meaning"].split(" Check")[0])
    if d["latest_warnings"]:
        lines.append("Latest warnings:")
        for w in d["latest_warnings"][:3]:
            risk = "" if w["risk_index"] is None else f", risk index {w['risk_index']:.0f}"
            lines.append(f"- {w['issued_at']} for {w['scope_id']}{risk} [{w['cite']}]")
    if d["precursors"]:
        lines.append("Precursor templates (retrospective screen):")
        lines += [
            f"- {p['template_id']} {p['template']}: {p['followed_by_onset']} of {p['quiet_hours_present']} "
            f"quiet hours with it were followed by an onset (q {_p(p['q_value'])}) [{p['cite']}]"
            for p in d["precursors"][:3]
        ]
    ev = tb.call("get_evaluation", {"area": "prediction"})
    if not _error(ev):
        lines.append("Measured against the labels and the derived target:")
        lines += _score_lines(ev)[:4]
    return "\n".join(lines)


def _probability(tb: Toolbox, q: str) -> str:
    return _risk(
        tb,
        q,
        prefix="LogPulse does not estimate probabilities: no score here has been calibrated. What it has "
        "is a relative risk index, described below.",
    )


_AREA_NAMES = {
    "templates": "Template mining",
    "detection": "Anomaly detection",
    "correlation": "Incident grouping",
    "prediction": "Prediction",
    "rca": "Root-cause analysis",
    "recovery": "Expected time to clear",
}
_AREAS = {
    "templates": re.compile(r"template|pars"),
    "detection": re.compile(r"detect|anomal"),
    "correlation": re.compile(r"incident|correlat|group"),
    "prediction": re.compile(r"predict|forecast|warning|risk"),
    "rca": re.compile(r"root|cause|rca|recommend"),
    "recovery": re.compile(r"recover|clear|how long|duration|mttr|resolv"),
}


def _score_lines(ev: dict) -> list[str]:
    c = ev["cite"]
    area = ev["area"]
    if area == "templates":
        return [
            f"- {r['variant']} annotations, {r['mode']}: grouping accuracy {r['ga']:.3f}, FGA {r['fga']:.3f} "
            f"on {r['lines']:,} lines [{c}]"
            for r in ev["results"]
        ]
    if area == "detection":
        return [
            f"- {s['protocol']} {s['detector']} ({s['segment']}): precision {_rate(s['precision'])}, "
            f"recall {_rate(s['recall'])} [{c}]"
            for s in ev["scores"]
            if s["labelled"]
        ]
    if area == "correlation":
        return [
            f"- {s['segment']}: {s['incidents']} incidents from {s['anomalies']} anomalies; "
            f"incident precision {_rate(s['incident_precision'])}, "
            f"labelled positives covered {_rate(s['positive_coverage'])} [{c}]"
            for s in ev["scores"]
        ]
    if area == "prediction":
        out = []
        for s in ev["scores"]:
            lift = "n/a" if s["lift"] is None else f"{s['lift']:.2f}"
            out.append(
                f"- {s['method']} against {s['against']} ({s['segment']}): "
                f"precision {_rate(s['precision'])}, recall {_rate(s['recall'])}, lift {lift} [{c}]"
            )
        return out
    if area == "recovery":
        return [
            f"- {s['method']}: actual inside the middle half {_rate(s['actual_inside_middle_half'])}, "
            f"median error {s['median_abs_error_min']} min, mean error {s['mean_abs_error_min']} min [{c}]"
            for s in ev["scores"]
            if s["scored"]
        ]
    lines = [
        f"- {s['method']}: {_rate(s['hits'])} of incidents point at the labelled category [{c}]"
        for s in ev["scores"]
    ]
    lines += [f"- {unit}: {text} [{c}]" for unit, text in ev.get("labelled_unit_checks", {}).items()]
    return lines


def _evaluation(tb: Toolbox, q: str) -> str:
    areas = [a for a, rx in _AREAS.items() if rx.search(q)] or list(_AREAS)
    lines: list[str] = []
    for area in areas:
        ev = tb.call("get_evaluation", {"area": area})
        if _error(ev):
            lines.append(f"{area}: not evaluated yet ({ev['error']})")
            continue
        against = "measured incident durations" if area == "recovery" else "the labels"
        lines.append(f"{_AREA_NAMES[area]} against {against}:")
        lines += _score_lines(ev)[:6]
        if ev.get("notes"):
            lines.append(f"Note: {ev['notes'][0]} [{ev['cite']}]")
    if not any("[" in line for line in lines):
        return _refuse("; ".join(lines))
    lines.append("Rates are k/n with 95% Clopper-Pearson intervals; nothing was tuned on the labels.")
    return "\n".join(lines)


def _anomalies(tb: Toolbox, _: str) -> str:
    d = tb.call("list_anomalies", {"limit": 5})
    if err := _error(d):
        return _refuse(err)
    counts = ", ".join(f"{k} {v:,}" for k, v in d["by_detector"].items())
    lines = [f"Anomalies per detector: {counts}.", d["note"], "Most severe:"]
    lines += [
        f"- {a['title']} ({a['detector']}, {a['severity']}, score {a['score']} "
        f"vs threshold {a['threshold']}) [{a['cite']}]"
        for a in d["anomalies"]
    ]
    return "\n".join(lines)


def _templates(tb: Toolbox, q: str) -> str:
    m = _QUOTED.search(q)
    if not m:
        return _refuse('put the message text in quotes, e.g. "interrupt", to search the log templates')
    d = tb.call("search_templates", {"text": m.group(1), "limit": 5})
    if err := _error(d):
        return _refuse(err)
    if not d["templates"]:
        return _refuse(f'no log template contains "{m.group(1)}"')
    lines = [f'{d["matching"]} templates contain "{m.group(1)}"; the most frequent:']
    lines += [
        f'- {t["template_id"]} "{t["template"]}": {t["lines"]:,} lines, {_date(t["first_seen"])} to '
        f"{_date(t['last_seen'])} [{t['cite']}]"
        for t in d["templates"]
    ]
    return "\n".join(lines)


def _recovery(tb: Toolbox, _: str) -> str:
    ev = tb.call("get_evaluation", {"area": "recovery"})
    if err := _error(ev):
        return _refuse(err)
    scores = [s for s in ev["scores"] if s["scored"]]
    if not scores:
        return _refuse("no incident had enough earlier incidents for an estimate")
    lines = [
        "Expected time to clear is how long earlier incidents of the same kind lasted until their alerts "
        f"stopped, known at each incident's first alert [{ev['cite']}]. Ask about one incident by its id "
        "for its own estimate. Checked against what each incident actually did:",
        *_score_lines(ev),
    ]
    ours, base = scores[0], next((s for s in scores if s["method"].startswith("baseline: all")), None)
    if base and ours["mean_abs_error_min"] is not None and base["mean_abs_error_min"] is not None:
        better = ours["mean_abs_error_min"] < base["mean_abs_error_min"]
        lines.append(
            f"Knowing the kind {'helps' if better else 'does not help'}: mean error "
            f"{ours['mean_abs_error_min']} min against {base['mean_abs_error_min']} min "
            f"when the kind is ignored [{ev['cite']}]."
        )
    lines.append(f"Note: {ev['notes'][0]} [{ev['cite']}]")
    return "\n".join(lines)


# --- routing --------------------------------------------------------------------------------------

Composer = Callable[[Toolbox, str], str]
ROUTES: list[tuple[str, re.Pattern[str], Composer]] = [
    ("probability", re.compile(r"\b(probabilit\w*|likelihood|likely|chance|odds)\b"), _probability),
    (
        "evaluation",
        re.compile(
            r"\b(accura\w*|reliab\w*|precision|recall|how good|how well|trust\w*|evaluat\w*|validat\w*|"
            r"false (alarm|positive)s?)\b"
        ),
        _evaluation,
    ),
    (
        "recovery",
        re.compile(r"\b(recover\w*|time to (clear|recover|resolve|fix)|how long|mttr|resolv\w*|downtime)\b"),
        _recovery,
    ),
    (
        "recommendations",
        re.compile(
            r"\b(recommend\w*|should (we|i)|what to do|fix\w*|prevent\w*|actions?|mitigat\w*|remediat\w*)\b"
        ),
        _recommendations,
    ),
    ("risk", re.compile(r"\b(risk\w*|predict\w*|forecast\w*|warning\w*|early|precursor\w*|future)\b"), _risk),
    ("templates", re.compile(r"\b(templates?|messages?|log lines?)\b"), _templates),
    ("root_causes", re.compile(r"\b(why|causes?|caused|root|reasons?)\b"), _root_causes),
    (
        "incidents",
        re.compile(r"\b(incidents?|worst|critical|severe|outages?|problems?|issues?|went wrong)\b"),
        _incidents,
    ),
    ("anomalies", re.compile(r"\b(anomal\w*|detect\w*|unusual|abnormal|spikes?|bursts?)\b"), _anomalies),
    (
        "summary",
        re.compile(r"\b(summary|summari[sz]e|overview|status|what happened|tell me about|health|dataset)\b"),
        _summary,
    ),
]


def route(question: str, dataset_id: str) -> str:
    """Name of the route a question takes (for tests and the response)."""
    q = question.lower()
    if _RESOURCE.search(q):
        return "unsupported_metric"
    if _OTHER_DATASET[dataset_id].search(q):
        return "other_dataset"
    if _INCIDENT_ID.search(q):
        return "incident"
    for name, rx, _ in ROUTES:
        if rx.search(q):
            return name
    return "unknown"


def answer(tb: Toolbox, question: str) -> str:
    name = route(question, tb.dataset_id)
    q = question.lower()
    if name == "unsupported_metric":
        return _refuse(
            "the logs contain no CPU, memory, disk or network measurements, and LogPulse does not invent "
            "them. Values it derives from message text are labelled as derived."
        )
    if name == "other_dataset":
        return _refuse(
            f"this answer covers {tb.dataset_id} only. Switch the dataset to ask about the other one; "
            "LogPulse never pools or compares the two datasets."
        )
    if name == "incident":
        return _incident(tb, question)
    if name == "unknown":
        return _refuse(f"I can answer questions about {CAPABILITIES}.")
    composer: Any = next(c for n, _, c in ROUTES if n == name)
    return composer(tb, q if name != "templates" else question)

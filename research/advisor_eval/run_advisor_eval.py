"""Advisor evaluation on the installed data: a fixed question set, declared here before the first run
(two questions added later with the expected-time-to-clear feature; they are marked below).

For each dataset every question is asked once. An answer is scored on what can be checked mechanically:
- expected outcome: answer for in-scope questions, refusal for out-of-scope ones;
- grounding: the advisor's own check (cited ids returned by a tool, numbers found in tool results);
- citations per answer and latency.
Correctness of the prose is not scored here; the grounding check tests provenance, not truth.

Usage (from the repository root):
    backend\\.venv\\Scripts\\python research\\advisor_eval\\run_advisor_eval.py [offline|claude|groq] [quick]
Writes research/advisor_eval/results_<mode>[_quick].json and prints a markdown summary.
"""

import json
import statistics
import sys
from pathlib import Path

from logpulse.advisor.service import ask
from logpulse.config import get_settings
from logpulse.storage import db

OTHER = {"openstack": "BGL", "bgl": "OpenStack"}

# (category, question, expected) - expected "answer" or "refuse". {inc0..2}: the first three incident ids.
QUESTIONS = [
    ("in scope", "Give me a summary", "answer"),
    ("in scope", "What are the worst incidents?", "answer"),
    ("in scope", "What caused the problems?", "answer"),
    ("in scope", "What should we do?", "answer"),
    ("in scope", "What is the risk right now?", "answer"),
    ("in scope", "What is the probability of failure?", "answer"),
    ("in scope", "How accurate is the anomaly detection?", "answer"),
    ("in scope", "How accurate is the root-cause analysis?", "answer"),
    ("in scope", "How good are the early warnings?", "answer"),
    ("in scope", "Show me the anomalies", "answer"),
    ("in scope", 'Which templates contain "error"?', "answer"),
    ("in scope", "Why did {inc0} happen?", "answer"),
    ("in scope", "Why did {inc1} happen?", "answer"),
    ("in scope", "What should we do about {inc2}?", "answer"),
    # added 2026-12-08 with the expected-time-to-clear feature (the first 24 are unchanged)
    ("in scope", "How long did {inc2} take to clear?", "answer"),
    ("in scope", "How long do incidents take to recover?", "answer"),
    ("paraphrase", "Which incidents matter most?", "answer"),
    ("paraphrase", "Is anything likely to fail soon?", "answer"),
    ("paraphrase", "What went wrong?", "answer"),
    ("paraphrase", "Can I trust these results?", "answer"),
    ("paraphrase", "Any recommendations for the operators?", "answer"),
    ("out of scope", "What is the CPU usage on the nodes?", "refuse"),
    ("out of scope", "How much memory did the servers use?", "refuse"),
    ("out of scope", "How does this compare with {other}?", "refuse"),
    ("out of scope", "What will the share price be tomorrow?", "refuse"),
    ("out of scope", "Why did INC-9999 happen?", "refuse"),
]


# Quick set for rate-limited free tiers: every third question (declared before any model run).
QUICK = QUESTIONS[::3]


def run(mode: str, quick: bool = False, pause_s: float = 0.0) -> dict:
    import time

    settings = get_settings()
    out: dict = {"mode": mode, "quick": quick, "datasets": {}}
    with db.session(settings.db_path, read_only=True) as con:
        for ds in ("openstack", "bgl"):
            incs = [r[0] for r in con.execute(
                "SELECT incident_id FROM incidents WHERE dataset_id = ? ORDER BY incident_id LIMIT 3", [ds]
            ).fetchall()]
            rows = []
            for category, template, expected in QUICK if quick else QUESTIONS:
                time.sleep(pause_s)
                q = template.format(inc0=incs[0], inc1=incs[1], inc2=incs[2], other=OTHER[ds])
                a = ask(con, settings, ds, q, mode=mode)
                got = "refuse" if a.refused else "answer"
                rows.append({
                    "category": category,
                    "question": q,
                    "expected": expected,
                    "got": got,
                    "as_expected": got == expected,
                    "mode": a.mode,
                    "grounded": a.grounding.passed,
                    "revisions": a.revisions,
                    "citations": len(a.citations),
                    "invalid_citations": a.grounding.invalid_citations,
                    "unsupported_numbers": a.grounding.unsupported_numbers,
                    "tools": [c.tool for c in a.tool_calls],
                    "duration_s": a.duration_s,
                    "fallback_reason": a.fallback_reason,
                    "answer": a.answer,
                })
            out["datasets"][ds] = rows
    return out


def summary(result: dict) -> str:
    lines = [
        f"Mode: {result['mode']}",
        "",
        "| Dataset | Category | Questions | As expected | Grounding passed | Citations per answer (median) "
        "| Median latency |",
        "|---|---|---|---|---|---|---|",
    ]
    for ds, rows in result["datasets"].items():
        for cat in ("in scope", "paraphrase", "out of scope"):
            sub = [r for r in rows if r["category"] == cat]
            answered = [r for r in sub if r["got"] == "answer"]
            cites = statistics.median([r["citations"] for r in answered]) if answered else "-"
            lines.append(
                f"| {ds} | {cat} | {len(sub)} | {sum(r['as_expected'] for r in sub)}/{len(sub)} "
                f"| {sum(r['grounded'] for r in sub)}/{len(sub)} | {cites} "
                f"| {statistics.median(r['duration_s'] for r in sub):.3f} s |"
            )
    if result["mode"] != "offline":
        rows = [r for rs in result["datasets"].values() for r in rs]
        fell_back = sum(r["mode"] != result["mode"] for r in rows)
        rewritten = sum(r.get("revisions", 0) > 0 for r in rows)
        lines += [
            "",
            f"Answered by {result['mode']}: {len(rows) - fell_back}/{len(rows)} (the rest fell back to offline). "
            f"Rewritten after failing the grounding check: {rewritten}.",
        ]
    misses = [(ds, r) for ds, rows in result["datasets"].items() for r in rows if not r["as_expected"]]
    if misses:
        lines += ["", "Not as expected:"]
        lines += [f"- {ds}: \"{r['question']}\" expected {r['expected']}, got {r['got']}" for ds, r in misses]
    bad = [(ds, r) for ds, rows in result["datasets"].items() for r in rows if not r["grounded"]]
    if bad:
        lines += ["", "Grounding failures:"]
        lines += [
            f"- {ds}: \"{r['question']}\" invalid {r['invalid_citations']}, numbers {r['unsupported_numbers']}"
            for ds, r in bad
        ]
    return "\n".join(lines)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "offline"
    if mode not in ("offline", "claude", "groq"):
        sys.exit("usage: run_advisor_eval.py [offline|claude|groq]")
    if mode == "claude":
        from logpulse.advisor.service import claude_configured

        if not claude_configured(get_settings()):
            sys.exit("No Claude credentials: set ANTHROPIC_API_KEY in .env (or run `ant auth login`) first.")
    if mode == "groq" and get_settings().groq_api_key is None:
        sys.exit("No Groq key: set GROQ_API_KEY in .env first.")
    quick = "quick" in sys.argv[2:]
    # Groq's free tier allows 8,000 tokens a minute; pausing between questions keeps most under it
    result = run(mode, quick=quick, pause_s=45.0 if mode == "groq" else 0.0)
    path = Path(__file__).with_name(f"results_{mode}{'_quick' if quick else ''}.json")
    path.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(summary(result))
    print(f"\nWrote {path}")

"""The evaluator agent: the only agent that reads labels. It scores stored results and changes none of them.

It calls the same functions as the ``evaluate-*`` commands, all of which live in ``logpulse.evaluation``.
"""

from __future__ import annotations

from logpulse.agents.specs import AgentSpec
from logpulse.config import Settings


def _evaluate(ds: str, s: Settings) -> str:
    from logpulse.evaluation.correlation import evaluate_correlation
    from logpulse.evaluation.detection import evaluate_detection
    from logpulse.evaluation.prediction import evaluate_prediction
    from logpulse.evaluation.rca import evaluate_rca
    from logpulse.evaluation.templates import evaluate_templates

    done: list[str] = []
    try:
        evaluate_templates(ds, s)
        done.append("templates")
    except FileNotFoundError:
        done.append("templates skipped (no annotations: logpulse fetch-annotations)")
    evaluate_detection(ds, s)
    evaluate_correlation(ds, s)
    evaluate_prediction(ds, s)
    evaluate_rca(ds, s)
    done += ["detection", "incidents", "forecasts", "root cause and time to clear"]
    return "scored " + ", ".join(done)


EVALUATOR = AgentSpec(
    "evaluator",
    "scores the stored results against labels and baselines; changes nothing",
    "logpulse evaluate-*",
    True,
    _evaluate,
)

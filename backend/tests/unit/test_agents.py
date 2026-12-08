"""Agent graph: routing, failure handling and the label boundary, with stand-in agents (no analysis)."""

from pathlib import Path

import pytest

import logpulse.agents as agents_pkg
from logpulse.agents.evaluator import EVALUATOR
from logpulse.agents.graph import ARTIFACT, build_graph, run_agents
from logpulse.agents.specs import ANALYSIS, AgentSpec
from logpulse.domain.models import AgentRun
from logpulse.storage import db


def _stub(name: str, calls: list[str], labels: bool = False, fail: bool = False) -> AgentSpec:
    def run(ds, s):
        calls.append(name)
        if fail:
            raise RuntimeError("boom")
        return f"{name} done"

    return AgentSpec(name, f"role of {name}", f"logpulse {name}", labels, run)


@pytest.fixture
def ingested(settings, parse_output):
    with db.session(settings.db_path) as con:
        db.init_schema(con)
        db.replace_dataset(con, parse_output.events, parse_output.ground_truth, parse_output.stats)
    return settings


def _specs(calls, fail_at=None):
    names = ["a", "b", "c"]
    return tuple(_stub(n, calls, fail=n == fail_at) for n in names), _stub("judge", calls, labels=True)


def test_agents_run_in_order_and_the_evaluator_only_last(ingested):
    calls: list[str] = []
    analysis, judge = _specs(calls)
    run = run_agents("openstack", ingested, evaluate=True, analysis=analysis, evaluator=judge)
    assert calls == ["a", "b", "c", "judge"] and run.status == "ok"
    assert [s.agent for s in run.steps] == ["inspector", "a", "b", "c", "judge"]
    assert [s.reads_labels for s in run.steps] == [False, False, False, False, True]
    assert run.path[0] == "inspector" and run.path[-2:] == ["judge", "supervisor"]
    with db.session(ingested.db_path, read_only=True) as con:
        assert db.get_artifact(con, "openstack", ARTIFACT, AgentRun) == run


def test_without_evaluate_no_label_reading_agent_runs(ingested):
    calls: list[str] = []
    analysis, judge = _specs(calls)
    run = run_agents("openstack", ingested, analysis=analysis, evaluator=judge)
    assert calls == ["a", "b", "c"] and not any(s.reads_labels for s in run.steps)


def test_a_failed_agent_stops_the_run_before_later_stages_and_the_evaluator(ingested):
    calls: list[str] = []
    analysis, judge = _specs(calls, fail_at="b")
    run = run_agents("openstack", ingested, evaluate=True, analysis=analysis, evaluator=judge)
    assert calls == ["a", "b"] and run.status == "failed"
    assert run.steps[-1].agent == "b" and run.steps[-1].status == "failed"
    assert run.steps[-1].summary == "RuntimeError: boom"


def test_start_from_skips_earlier_agents_and_rejects_unknown_names(ingested):
    calls: list[str] = []
    analysis, judge = _specs(calls)
    run_agents("openstack", ingested, start_from="b", analysis=analysis, evaluator=judge)
    assert calls == ["b", "c"]
    with pytest.raises(ValueError, match="unknown agent"):
        run_agents("openstack", ingested, start_from="zzz", analysis=analysis, evaluator=judge)


def test_inspector_stops_a_dataset_that_was_not_ingested(ingested):
    calls: list[str] = []
    analysis, judge = _specs(calls)
    run = run_agents("bgl", ingested, evaluate=True, analysis=analysis, evaluator=judge)
    assert calls == [] and run.status == "failed"
    assert run.steps[0].summary == "not ingested; run: logpulse ingest bgl"


def test_real_graph_has_every_stage_and_one_label_reader(settings):
    g = build_graph(settings).get_graph()
    names = [s.name for s in ANALYSIS]
    assert names == ["template_miner", "anomaly_detector", "correlator", "forecaster", "root_cause_analyst"]
    assert set(names) | {"inspector", "supervisor", "evaluator"} <= set(g.nodes)
    assert [s.name for s in (*ANALYSIS, EVALUATOR) if s.reads_labels] == ["evaluator"]
    out = {(e.source, e.target) for e in g.edges}
    assert all((n, "supervisor") in out for n in [*names, "evaluator"])


def test_only_the_evaluator_module_imports_evaluation_code():
    root = Path(agents_pkg.__file__).parent
    for f in root.rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert "ground_truth" not in text, f
        if f.name != "evaluator.py":
            assert "logpulse.evaluation" not in text, f

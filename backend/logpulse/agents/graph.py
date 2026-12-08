"""The pipeline as a LangGraph state graph.

    START -> inspector -> supervisor -> template_miner -> supervisor -> ... -> root_cause_analyst
          -> supervisor -> [evaluator -> supervisor] -> END

The inspector checks that the dataset was ingested. The supervisor sends the run to the next agent in
the plan, to the evaluator once the plan is empty (only if asked), or to the end; it also ends the run as
soon as an agent fails, so no stage runs on stale input. The agents are deterministic: LangGraph does
the orchestration, the routing and the run record, not the analysis. Nothing here calls a language model.
"""

from __future__ import annotations

import operator
import time
from datetime import UTC, datetime
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from logpulse.agents.evaluator import EVALUATOR
from logpulse.agents.specs import ANALYSIS, AgentSpec
from logpulse.config import Settings
from logpulse.domain.models import AgentEdge, AgentGraphView, AgentNode, AgentRun, AgentStep
from logpulse.storage import db

ARTIFACT = "agent_run"
INSPECTOR = "inspector"
SUPERVISOR = "supervisor"
NOTES = [
    "Each agent runs one existing pipeline stage unchanged; a graph run stores what the CLI commands store.",
    "Only the evaluator reads labels, and the supervisor sends the run to it only after every analysis "
    "agent has finished, so no label can reach an analysis agent.",
    "The agents are deterministic. LangGraph routes between them and records the run; no language model "
    "is called here.",
]
ROLES = {
    INSPECTOR: "checks that the dataset was ingested",
    SUPERVISOR: "routes to the next agent, to the evaluator, or to the end",
}


class PipelineState(TypedDict):
    dataset_id: str
    plan: list[str]
    evaluate: bool
    evaluated: bool
    failed: str | None
    steps: Annotated[list[AgentStep], operator.add]
    path: Annotated[list[str], operator.add]


def _step(
    spec_name: str, role: str, command: str, labels: bool, t0: float, at: datetime, ok: bool, text: str
):
    return AgentStep(
        agent=spec_name,
        role=role,
        status="ok" if ok else "failed",
        reads_labels=labels,
        command=command,
        started_at=at,
        duration_s=round(time.perf_counter() - t0, 3),
        summary=text,
    )


def build_graph(
    settings: Settings, analysis: tuple[AgentSpec, ...] = ANALYSIS, evaluator: AgentSpec = EVALUATOR
):
    """Compile the agent graph. Tests pass stand-in specs to check the routing without data."""

    def inspector(state: PipelineState) -> dict:
        t0, at, ds = time.perf_counter(), datetime.now(UTC), state["dataset_id"]
        status = {}
        if settings.db_path.exists():
            with db.session(settings.db_path, read_only=True) as con:
                status = db.dataset_status(con)
        info = status.get(ds)
        ok = bool(info and info["event_count"])
        text = f"{info['event_count']:,} events stored" if ok else f"not ingested; run: logpulse ingest {ds}"
        step = _step(INSPECTOR, ROLES[INSPECTOR], "logpulse ingest", False, t0, at, ok, text)
        return {"steps": [step], "path": [INSPECTOR], "failed": None if ok else INSPECTOR}

    def supervisor(state: PipelineState) -> dict:
        return {"path": [SUPERVISOR]}

    def route(state: PipelineState) -> str:
        if state["failed"]:
            return END
        if state["plan"]:
            return state["plan"][0]
        if state["evaluate"] and not state["evaluated"]:
            return evaluator.name
        return END

    def agent_node(spec: AgentSpec):
        def node(state: PipelineState) -> dict:
            t0, at = time.perf_counter(), datetime.now(UTC)
            try:
                text, ok = spec.run(state["dataset_id"], settings), True
            except Exception as exc:  # recorded in the run, and the supervisor stops the run
                text, ok = (
                    f"{type(exc).__name__}: {str(exc).splitlines()[0][:300] if str(exc) else ''}",
                    False,
                )
            out: dict = {
                "steps": [_step(spec.name, spec.role, spec.command, spec.reads_labels, t0, at, ok, text)],
                "path": [spec.name],
                "failed": None if ok else spec.name,
            }
            if spec.reads_labels:
                out["evaluated"] = True
            else:
                out["plan"] = state["plan"][1:]
            return out

        return node

    g = StateGraph(PipelineState)
    g.add_node(INSPECTOR, inspector)
    g.add_node(SUPERVISOR, supervisor)
    for spec in (*analysis, evaluator):
        g.add_node(spec.name, agent_node(spec))
        g.add_edge(spec.name, SUPERVISOR)
    g.add_edge(START, INSPECTOR)
    g.add_edge(INSPECTOR, SUPERVISOR)
    targets = {s.name: s.name for s in (*analysis, evaluator)} | {END: END}
    g.add_conditional_edges(SUPERVISOR, route, targets)
    return g.compile()


def run_agents(
    dataset_id: str,
    settings: Settings,
    evaluate: bool = False,
    start_from: str | None = None,
    analysis: tuple[AgentSpec, ...] = ANALYSIS,
    evaluator: AgentSpec = EVALUATOR,
) -> AgentRun:
    names = [s.name for s in analysis]
    first = start_from or names[0]
    if first not in names:
        raise ValueError(f"unknown agent '{first}'; choose one of: {', '.join(names)}")
    started = datetime.now(UTC)
    state = build_graph(settings, analysis, evaluator).invoke(
        {
            "dataset_id": dataset_id,
            "plan": names[names.index(first) :],
            "evaluate": evaluate,
            "evaluated": False,
            "failed": None,
            "steps": [],
            "path": [],
        },
        {"recursion_limit": 4 * (len(names) + 3)},
    )
    run = AgentRun(
        dataset_id=dataset_id,
        started_at=started,
        finished_at=datetime.now(UTC),
        status="failed" if state["failed"] else "ok",
        evaluate=evaluate,
        start_from=first,
        steps=state["steps"],
        path=state["path"],
        notes=NOTES,
    )
    if settings.db_path.exists():
        with db.session(settings.db_path) as con:
            db.init_schema(con)
            db.put_artifact(con, dataset_id, ARTIFACT, run)
    return run


def graph_view(settings: Settings, dataset_id: str, last_run: AgentRun | None) -> AgentGraphView:
    compiled = build_graph(settings)
    specs = {s.name: s for s in (*ANALYSIS, EVALUATOR)}
    g = compiled.get_graph()
    nodes = []
    for nid in g.nodes:
        spec = specs.get(nid)
        role = spec.role if spec else ROLES.get(nid, nid.strip("_"))
        nodes.append(
            AgentNode(
                id=nid,
                role=role,
                reads_labels=bool(spec and spec.reads_labels),
                command=spec.command if spec else None,
            )
        )
    edges = [AgentEdge(source=e.source, target=e.target, conditional=bool(e.conditional)) for e in g.edges]
    return AgentGraphView(
        dataset_id=dataset_id,
        nodes=nodes,
        edges=edges,
        mermaid=g.draw_mermaid(),
        last_run=last_run,
        notes=NOTES,
    )

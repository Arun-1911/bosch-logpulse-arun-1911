r"""Model-backed advisor as a LangGraph graph (the model chooses which tools to call).

    START -> model -> tools -> model -> ... -> check -> END
                                          +-> repair -> model  (at most MAX_REVISIONS times)

The ``model`` node (named after the provider: ``claude`` or ``groq``) calls the model; ``tools`` runs the
tool calls it asked for through ``Toolbox.run`` (which records the citations and numbers the grounding
check needs); ``check`` runs the same grounding check the API applies to every answer; ``repair`` sends a
failed answer back with the exact problems (ids no tool returned, numbers no tool result contains).
Providers differ only in how they call the model and format messages (``Provider``); the graph, the
tools, the rules and the check are shared. The model reads stored results only through the tools; it has
no other tools, no web access and no access to the labels. Fake clients drive it in tests.
"""

from __future__ import annotations

import operator
from dataclasses import dataclass, field
from typing import Annotated, Any, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from logpulse.advisor.grounding import REFUSAL, check, is_refusal
from logpulse.advisor.tools import TOOLS, Toolbox
from logpulse.datasets.registry import DATASETS

FALLBACK_BETA = "server-side-fallback-2026-07-01"
EFFORT = "medium"
MAX_TOKENS = 16_000
MAX_REVISIONS = 1

SYSTEM = """You are the LogPulse advisor. You answer questions about one log dataset, {name} \
(id "{dataset_id}"), using only the tools provided. They read results that LogPulse computed and stored: \
anomalies, incidents, risk tiers, root-cause hypotheses, recommendations, forecasts, expected time to \
clear and evaluations.

Rules:
- Call tools before answering. Never answer from general knowledge about these systems. Request all \
the tools you need in one turn where you can.
- End every factual sentence with one or more citation markers copied exactly from the "cite" fields \
of tool results, in square brackets, e.g. [incident:INC-0003]. Cite only ids a tool returned here.
- State only numbers, dates and ids that appear in tool results, written as the tools give them \
(e.g. "138/182 = 0.76"). Do not turn rates into new percentages or compute new statistics.
- Scores, p-values and the risk index are not probabilities; never describe them as probabilities or \
chances. Root-cause hypotheses are associations in the logs, not proven causes.
- The logs have no CPU, memory, disk or network measurements; never estimate them.
- You see this dataset only. Never compare it with, or draw on, another dataset.
- To say how good an analysis is, call get_evaluation and report every method it lists with its \
k/n and interval, saying which beat the baselines and which do not. Keep its notes: items it \
excludes are excluded, not counted as misses.
- Refuse only when no tool result answers the question: then reply with a sentence beginning exactly \
"{refusal}" followed by the reason, and say what you can answer instead. If the tools answer it, \
answer; do not start with that sentence.
- For a question about one incident, lead with the answer (the first-ranked hypothesis), then its risk \
tier and expected time to clear if get_incident returns them, then why (evidence), then what to do \
(recommendations). The expected time to clear is how long earlier incidents lasted, not a promise; if \
get_incident gives no estimate (basis "not enough history"), say there is none and never present the \
incident's own duration as an expectation.
- Write plain text: short paragraphs or lines starting with "- ". No headings or tables. At most 250 \
words."""


class AdvisorError(Exception):
    """The model advisor could not produce an answer (the caller falls back to offline)."""


class MessagesClient(Protocol):
    @property
    def beta(self) -> Any: ...


def tool_schemas() -> list[dict]:
    return [spec.schema() for spec in TOOLS.values()]


def system_prompt(dataset_id: str) -> str:
    return SYSTEM.format(name=DATASETS[dataset_id].name, dataset_id=dataset_id, refusal=REFUSAL)


@dataclass(frozen=True)
class AdvisorRun:
    text: str
    model: str
    revisions: int = 0
    trace: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Call:
    id: str
    name: str
    args: dict | None  # None: the model sent arguments that are not a JSON object


@dataclass(frozen=True)
class Step:
    """One model response, normalised: stop is refusal | pause | tools | answer."""

    stop: str
    model: str
    messages: list[dict] = field(default_factory=list)  # to append to the conversation
    calls: list[Call] = field(default_factory=list)
    answer: str | None = None


class Provider(Protocol):
    name: str

    def start(self, question: str) -> list[dict]: ...

    def step(self, messages: list[dict]) -> Step: ...

    def tool_results(self, results: list[tuple[Call, str, bool]]) -> list[dict]: ...

    def note(self, text: str) -> list[dict]: ...


class ClaudeProvider:
    """Anthropic Messages API (beta namespace for the server-side refusal fallback)."""

    name = "claude"

    def __init__(self, client: MessagesClient, model: str, dataset_id: str):
        self.client, self.model = client, model
        self.system, self.tools = system_prompt(dataset_id), tool_schemas()

    def start(self, question: str) -> list[dict]:
        return [{"role": "user", "content": question}]

    def step(self, messages: list[dict]) -> Step:
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=MAX_TOKENS,
            betas=[FALLBACK_BETA],
            fallbacks="default",  # server-side retry on another model if this one declines
            output_config={"effort": EFFORT},
            cache_control={"type": "ephemeral"},  # tools + system prompt are identical per dataset
            system=self.system,
            tools=self.tools,
            messages=messages,
        )
        if response.stop_reason == "refusal":
            return Step("refusal", response.model)
        if response.stop_reason == "max_tokens":
            raise AdvisorError("the answer was cut off at the output limit")
        appended = [{"role": "assistant", "content": response.content}]
        if response.stop_reason == "pause_turn":
            return Step("pause", response.model, appended)
        calls = [
            Call(b.id, b.name, b.input if isinstance(b.input, dict) else None)
            for b in response.content
            if b.type == "tool_use"
        ]
        if calls:
            return Step("tools", response.model, appended, calls)
        answer = "".join(b.text for b in response.content if b.type == "text").strip()
        return Step("answer", response.model, appended, answer=answer)

    def tool_results(self, results: list[tuple[Call, str, bool]]) -> list[dict]:
        content = []
        for call, text, is_error in results:
            r: dict[str, Any] = {"type": "tool_result", "tool_use_id": call.id, "content": text}
            if is_error:
                r["is_error"] = True
            content.append(r)
        return [{"role": "user", "content": content}]

    def note(self, text: str) -> list[dict]:
        return [{"role": "user", "content": text}]


class _State(TypedDict):
    messages: list[dict]
    turns: int
    revisions: int
    answer: str | None
    model: str | None
    calls: list[Call]
    stop: str
    trace: Annotated[list[str], operator.add]


def _problems(text: str, tb: Toolbox) -> list[str]:
    """What the grounding check found wrong with a final answer (empty if it passes or is a refusal)."""
    if is_refusal(text):
        return []
    g, _ = check(text, tb.citations, tb.outputs)
    out = []
    if g.invalid_citations:
        out.append("these citations were not returned by any tool here: " + ", ".join(g.invalid_citations))
    if g.unsupported_numbers:
        out.append("these numbers or dates appear in no tool result: " + ", ".join(g.unsupported_numbers))
    if g.uncited:
        out.append("it cites nothing")
    return out


def build_graph(provider: Provider, tb: Toolbox, max_turns: int):
    node = provider.name

    def call_model(state: _State) -> dict:
        if state["turns"] >= max_turns:
            raise AdvisorError(f"no final answer within {max_turns} model turns")
        step = provider.step(state["messages"])
        out: dict = {
            "turns": state["turns"] + 1,
            "model": step.model,
            "trace": [node],
            "stop": step.stop,
            "messages": [*state["messages"], *step.messages],
        }
        if step.stop == "refusal":
            return out | {"answer": f"{REFUSAL}: the model declined to answer this question."}
        if step.stop == "tools":
            return out | {"calls": step.calls}
        if step.stop == "answer":
            if not step.answer:
                raise AdvisorError("the model returned no text")
            return out | {"answer": step.answer}
        return out

    def run_tools(state: _State) -> dict:
        results = []
        for call in state["calls"]:
            if call.args is None:
                results.append((call, "Error: tool arguments must be a JSON object", True))
            else:
                text, is_error = tb.run(call.name, call.args)
                results.append((call, text, is_error))
        return {
            "messages": [*state["messages"], *provider.tool_results(results)],
            "calls": [],
            "trace": ["tools"],
        }

    def grounding(state: _State) -> dict:
        return {"trace": ["check"]}

    def after_check(state: _State) -> str:
        if state["revisions"] < MAX_REVISIONS and _problems(state["answer"] or "", tb):
            return "repair"
        return END

    def repair(state: _State) -> dict:
        problems = "; ".join(_problems(state["answer"] or "", tb))
        note = (
            f"LogPulse's grounding check rejected that answer: {problems}. Write the whole answer again so "
            "that it passes: cite only ids that a tool returned in this conversation and state only numbers "
            "that appear in tool results (call a tool if you need one). Do not mention this check."
        )
        return {
            "messages": [*state["messages"], *provider.note(note)],
            "revisions": state["revisions"] + 1,
            "answer": None,
            "trace": ["repair"],
        }

    def after_model(state: _State) -> str:
        return {"refusal": END, "pause": node, "tools": "tools", "answer": "check"}[state["stop"]]

    g = StateGraph(_State)
    g.add_node(node, call_model)
    g.add_node("tools", run_tools)
    g.add_node("check", grounding)
    g.add_node("repair", repair)
    g.add_edge(START, node)
    g.add_conditional_edges(node, after_model, [node, "tools", "check", END])
    g.add_edge("tools", node)
    g.add_conditional_edges("check", after_check, ["repair", END])
    g.add_edge("repair", node)
    return g.compile()


def run_provider(provider: Provider, tb: Toolbox, question: str, max_turns: int) -> AdvisorRun:
    """Answer one question through the advisor graph with any provider."""
    state = build_graph(provider, tb, max_turns).invoke(
        {
            "messages": provider.start(question),
            "turns": 0,
            "revisions": 0,
            "answer": None,
            "model": None,
            "calls": [],
            "stop": "",
            "trace": [],
        },
        {"recursion_limit": 4 * max_turns + 8},
    )
    return AdvisorRun(state["answer"], state["model"], state["revisions"], state["trace"])


def run(client: MessagesClient, tb: Toolbox, question: str, model: str, max_turns: int) -> AdvisorRun:
    """Answer one question with Claude."""
    return run_provider(ClaudeProvider(client, model, tb.dataset_id), tb, question, max_turns)

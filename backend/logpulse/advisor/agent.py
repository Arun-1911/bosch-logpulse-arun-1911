"""Claude advisor: a tool-using loop over the Messages API (the model chooses which tools to call).

The loop is written out rather than using the SDK's beta tool runner so that every tool result passes
through ``Toolbox.run`` (which records the citations and numbers the grounding check needs) and so a
fake client can drive it in tests. The model can only read stored results through the tools; it has no
other tools, no web access and no access to the labels.
"""

from __future__ import annotations

from typing import Any, Protocol

from logpulse.advisor.grounding import REFUSAL
from logpulse.advisor.tools import TOOLS, Toolbox
from logpulse.datasets.registry import DATASETS

FALLBACK_BETA = "server-side-fallback-2026-07-01"
EFFORT = "medium"
MAX_TOKENS = 16_000

SYSTEM = """You are the LogPulse advisor. You answer questions about one log dataset, {name} \
(id "{dataset_id}"), using only the tools provided. They read results that LogPulse computed and stored: \
anomalies, incidents, risk tiers, root-cause hypotheses, recommendations, forecasts, expected time to \
clear and evaluations.

Rules:
- Call tools before answering. Never answer from general knowledge about these systems.
- End every factual sentence with one or more citation markers copied exactly from the "cite" fields \
of tool results, in square brackets, e.g. [incident:INC-0003]. Cite only ids a tool returned here.
- State only numbers, dates and ids that appear in tool results. Rounding and unit conversion are \
fine; new statistics are not.
- Scores, p-values and the risk index are not probabilities; never describe them as probabilities or \
chances. Root-cause hypotheses are associations in the logs, not proven causes.
- The logs have no CPU, memory, disk or network measurements; never estimate them.
- You see this dataset only. Never compare it with, or draw on, another dataset.
- To say how good an analysis is, call get_evaluation and report its intervals and baselines, \
including results that are poor.
- If the tools cannot answer, reply with a sentence beginning exactly "{refusal}" followed by the \
reason, then say what you can answer instead.
- For a question about one incident, lead with the answer (the first-ranked hypothesis), then its risk \
tier and expected time to clear if get_incident returns them, then why (evidence), then what to do \
(recommendations). The expected time to clear is how long earlier incidents lasted, not a promise.
- Write plain text: short paragraphs or lines starting with "- ". No headings or tables. At most 250 \
words."""


class AdvisorError(Exception):
    """The Claude advisor could not produce an answer (the caller falls back to offline)."""


class MessagesClient(Protocol):
    @property
    def beta(self) -> Any: ...


def tool_schemas() -> list[dict]:
    return [spec.schema() for spec in TOOLS.values()]


def system_prompt(dataset_id: str) -> str:
    return SYSTEM.format(name=DATASETS[dataset_id].name, dataset_id=dataset_id, refusal=REFUSAL)


def run(client: MessagesClient, tb: Toolbox, question: str, model: str, max_turns: int) -> tuple[str, str]:
    """Answer one question; returns (answer text, model that answered)."""
    messages: list[dict] = [{"role": "user", "content": question}]
    tools = tool_schemas()
    system = system_prompt(tb.dataset_id)
    for _ in range(max_turns):
        response = client.beta.messages.create(
            model=model,
            max_tokens=MAX_TOKENS,
            betas=[FALLBACK_BETA],
            fallbacks="default",  # server-side retry on another model if this one declines
            output_config={"effort": EFFORT},
            cache_control={"type": "ephemeral"},  # tools + system prompt are identical per dataset
            system=system,
            tools=tools,
            messages=messages,
        )
        if response.stop_reason == "refusal":
            return f"{REFUSAL}: the model declined to answer this question.", response.model
        if response.stop_reason == "max_tokens":
            raise AdvisorError("the answer was cut off at the output limit")
        messages.append({"role": "assistant", "content": response.content})
        calls = [b for b in response.content if b.type == "tool_use"]
        if response.stop_reason == "pause_turn":
            continue
        if calls:
            results = []
            for block in calls:
                text, is_error = tb.run(block.name, block.input if isinstance(block.input, dict) else {})
                result: dict[str, Any] = {"type": "tool_result", "tool_use_id": block.id, "content": text}
                if is_error:
                    result["is_error"] = True
                results.append(result)
            messages.append({"role": "user", "content": results})
            continue
        answer = "".join(b.text for b in response.content if b.type == "text").strip()
        if not answer:
            raise AdvisorError("the model returned no text")
        return answer, response.model
    raise AdvisorError(f"no final answer within {max_turns} model turns")

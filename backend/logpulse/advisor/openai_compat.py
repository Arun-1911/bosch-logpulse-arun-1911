"""Groq (or any OpenAI-compatible chat completions API) as the advisor's model.

Same graph, tools, rules and grounding check as Claude (``agent.py``); only the wire format differs. Plain
``httpx`` rather than another SDK, so tests drive it through a mock transport. Groq's free tier serves
``openai/gpt-oss-120b``; a local Ollama works by pointing ``groq_base_url`` at it.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any

import httpx

from logpulse.advisor.agent import AdvisorError, Call, Step, system_prompt, tool_schemas

MAX_COMPLETION_TOKENS = 4_096
MAX_RATE_WAIT_S = 60.0  # wait out a rate limit this short (Groq says how long), else fall back
RATE_RETRIES = 2


def openai_tools() -> list[dict]:
    return [
        {
            "type": "function",
            "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]},
        }
        for t in tool_schemas()
    ]


class OpenAICompatProvider:
    name = "groq"

    def __init__(
        self,
        http: httpx.Client,
        base_url: str,
        api_key: str,
        model: str,
        dataset_id: str,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.sleep = sleep
        self.http, self.url, self.model = http, base_url.rstrip("/") + "/chat/completions", model
        self.headers = {"Authorization": f"Bearer {api_key}"}
        self.system, self.tools = system_prompt(dataset_id), openai_tools()

    def start(self, question: str) -> list[dict]:
        return [{"role": "system", "content": self.system}, {"role": "user", "content": question}]

    def step(self, messages: list[dict]) -> Step:
        body = {
            "model": self.model,
            "messages": messages,
            "tools": self.tools,
            "tool_choice": "auto",
            "temperature": 0,
            "max_completion_tokens": MAX_COMPLETION_TOKENS,
        }
        for attempt in range(RATE_RETRIES + 1):
            try:
                r = self.http.post(self.url, json=body, headers=self.headers)
            except httpx.HTTPError as exc:
                raise AdvisorError(f"{type(exc).__name__}: {exc}") from exc
            wait = _retry_after(r) if r.status_code == 429 else None
            if wait is None or wait > MAX_RATE_WAIT_S or attempt == RATE_RETRIES:
                break
            self.sleep(wait + 0.5)
        if r.status_code != 200:
            raise AdvisorError(f"HTTP {r.status_code}: {_error_text(r)}")
        data = r.json()
        choice = data["choices"][0]
        msg, finish = choice["message"], choice.get("finish_reason")
        model = data.get("model") or self.model
        if finish == "length":
            raise AdvisorError("the answer was cut off at the output limit")
        calls_raw = msg.get("tool_calls") or []
        if calls_raw:
            calls = [
                Call(c["id"], c["function"]["name"], _args(c["function"].get("arguments"))) for c in calls_raw
            ]
            # echo back only role, content and tool_calls, not provider extras such as reasoning text
            assistant = {"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls_raw}
            return Step("tools", model, [assistant], calls)
        answer = normalise((msg.get("content") or "").strip())
        return Step("answer", model, [{"role": "assistant", "content": answer}], answer=answer)

    def tool_results(self, results: list[tuple[Call, str, bool]]) -> list[dict]:
        # this API has no error flag on tool results; Toolbox error texts already say what went wrong
        return [{"role": "tool", "tool_call_id": call.id, "content": text} for call, text, _ in results]

    def note(self, text: str) -> list[dict]:
        return [{"role": "user", "content": text}]


def _args(raw: Any) -> dict | None:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _retry_after(r: httpx.Response) -> float | None:
    """Seconds the server asks us to wait (Retry-After header), if it says."""
    try:
        return float(r.headers["retry-after"])
    except (KeyError, ValueError):
        return None


def _error_text(r: httpx.Response) -> str:
    try:
        err = r.json().get("error", {})
        text = str(err.get("message") or err)
    except ValueError:
        text = r.text
    return re.sub(r"\s+in organization `?[\w-]+`?", "", text)[:200]  # account ids are not shown in the UI


# gpt-oss writes dates with non-breaking hyphens (2017‑05‑14) and citations in CJK brackets;
# map them to ASCII so the stored values and [kind:id] markers match what the tools returned.
_ASCII = str.maketrans({"‐": "-", "‑": "-", "‒": "-", "–": "-", "【": "[", "】": "]"})


def normalise(text: str) -> str:
    return text.translate(_ASCII)

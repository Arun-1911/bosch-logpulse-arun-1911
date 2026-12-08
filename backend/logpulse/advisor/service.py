"""Entry point: pick the advisor mode, answer, run the grounding check, return an ``AdvisorAnswer``."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import anthropic
import duckdb
import httpx

from logpulse.advisor import agent, offline
from logpulse.advisor.grounding import check, is_refusal
from logpulse.advisor.openai_compat import OpenAICompatProvider
from logpulse.advisor.tools import TOOLS, Toolbox
from logpulse.config import Settings
from logpulse.domain.models import AdvisorAnswer, AdvisorStatus, AdvisorTool

Mode = Literal["auto", "claude", "groq", "offline"]
NO_CREDENTIALS = "No Claude API credentials (set ANTHROPIC_API_KEY or run `ant auth login`); answered offline"
NO_GROQ_KEY = "No Groq API key (set GROQ_API_KEY); answered offline"
NO_MODEL = "No Claude or Groq credentials (set ANTHROPIC_API_KEY or GROQ_API_KEY); answered offline"
LABEL = {"claude": "Claude", "groq": "Groq"}


def _profile_exists() -> bool:
    """An `ant auth login` profile, which the SDK's zero-argument client reads on its own."""
    base = Path(os.environ.get("ANTHROPIC_CONFIG_DIR", Path.home() / ".config" / "anthropic"))
    return base.is_dir() and any(base.iterdir())


def claude_configured(settings: Settings) -> bool:
    return bool(settings.anthropic_api_key or os.environ.get("ANTHROPIC_AUTH_TOKEN") or _profile_exists())


def groq_configured(settings: Settings) -> bool:
    return settings.groq_api_key is not None


def pick(settings: Settings, requested: str, claude_ok: bool, groq_ok: bool) -> tuple[str, str | None]:
    """(provider to use, or "offline"; why a requested model was not used)."""
    if requested == "offline":
        return "offline", None
    if requested == "claude":
        return ("claude", None) if claude_ok else ("offline", NO_CREDENTIALS)
    if requested == "groq":
        return ("groq", None) if groq_ok else ("offline", NO_GROQ_KEY)
    if claude_ok:
        return "claude", None
    if groq_ok:
        return "groq", None
    return "offline", NO_MODEL


def make_client(settings: Settings) -> anthropic.Anthropic | None:
    if not claude_configured(settings):
        return None
    key = settings.anthropic_api_key
    kwargs = {"api_key": key.get_secret_value()} if key else {}
    return anthropic.Anthropic(timeout=120.0, max_retries=2, **kwargs)


def status(settings: Settings) -> AdvisorStatus:
    claude_ok, groq_ok = claude_configured(settings), groq_configured(settings)
    default, _ = pick(settings, settings.advisor_mode, claude_ok, groq_ok)
    notes = [
        "Every mode answers only from the same read-only tools over stored results, and every answer is "
        "checked: citations must be ids a tool returned, numbers must appear in a tool result.",
        "Offline mode is deterministic and understands a fixed set of question types; it refuses the rest.",
    ]
    if not claude_ok and not groq_ok:
        notes.append(
            "No model credentials found: set ANTHROPIC_API_KEY (or run `ant auth login`) for Claude, or "
            "GROQ_API_KEY for Groq's free tier, to enable a model-backed advisor."
        )
    return AdvisorStatus(
        claude_configured=claude_ok,
        groq_configured=groq_ok,
        model=settings.advisor_model,
        groq_model=settings.groq_model,
        default_mode=default,
        tools=[AdvisorTool(name=s.name, description=s.description) for s in TOOLS.values()],
        notes=notes,
    )


def ask(
    con: duckdb.DuckDBPyConnection,
    settings: Settings,
    dataset_id: str,
    question: str,
    mode: Mode | None = None,
    client: agent.MessagesClient | None = None,
    http: httpx.Client | None = None,
) -> AdvisorAnswer:
    started = time.perf_counter()
    requested = mode or settings.advisor_mode
    tb = Toolbox(con, dataset_id)
    text: str | None = None
    model: str | None = None
    revisions, trace = 0, []
    use, fallback = pick(
        settings,
        requested,
        client is not None or claude_configured(settings),
        http is not None or groq_configured(settings),
    )
    if use != "offline":
        try:
            result = _run_model(use, settings, tb, question, client, http)
            text, model, revisions, trace = result.text, result.model, result.revisions, result.trace
        except (anthropic.APIError, agent.AdvisorError) as exc:
            reason = f"{type(exc).__name__}: {_short(exc)}"
            fallback = f"{LABEL[use]} advisor unavailable ({reason}); answered offline"
            tb = Toolbox(con, dataset_id)
            use = "offline"
    if text is None:
        text = offline.answer(tb, question)
    grounding, citations = check(text, tb.citations, tb.outputs)
    return AdvisorAnswer(
        dataset_id=dataset_id,
        question=question,
        mode=use if text is not None and model else "offline",
        model=model,
        answer=text,
        refused=is_refusal(text),
        citations=citations,
        tool_calls=tb.calls,
        grounding=grounding,
        fallback_reason=fallback,
        generated_at=datetime.now(UTC),
        duration_s=round(time.perf_counter() - started, 3),
        revisions=revisions,
        trace=trace,
    )


def _run_model(
    use: str,
    settings: Settings,
    tb: Toolbox,
    question: str,
    client: agent.MessagesClient | None,
    http: httpx.Client | None,
) -> agent.AdvisorRun:
    turns = settings.advisor_max_turns
    if use == "claude":
        client = client or make_client(settings)
        return agent.run(client, tb, question, settings.advisor_model, turns)
    key = settings.groq_api_key.get_secret_value() if settings.groq_api_key else "unset"
    own = http is None
    http = http or httpx.Client(timeout=120.0)
    try:
        provider = OpenAICompatProvider(http, settings.groq_base_url, key, settings.groq_model, tb.dataset_id)
        return agent.run_provider(provider, tb, question, turns)
    finally:
        if own:
            http.close()


def _short(exc: Exception) -> str:
    msg = getattr(exc, "message", None) or str(exc)
    return msg.splitlines()[0][:200] if msg else "no detail"

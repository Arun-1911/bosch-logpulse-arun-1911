"""Entry point: pick the advisor mode, answer, run the grounding check, return an ``AdvisorAnswer``."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import anthropic
import duckdb

from logpulse.advisor import agent, offline
from logpulse.advisor.grounding import check, is_refusal
from logpulse.advisor.tools import TOOLS, Toolbox
from logpulse.config import Settings
from logpulse.domain.models import AdvisorAnswer, AdvisorStatus, AdvisorTool

Mode = Literal["auto", "claude", "offline"]
NO_CREDENTIALS = "No Claude API credentials (set ANTHROPIC_API_KEY or run `ant auth login`); answered offline"


def _profile_exists() -> bool:
    """An `ant auth login` profile, which the SDK's zero-argument client reads on its own."""
    base = Path(os.environ.get("ANTHROPIC_CONFIG_DIR", Path.home() / ".config" / "anthropic"))
    return base.is_dir() and any(base.iterdir())


def claude_configured(settings: Settings) -> bool:
    return bool(settings.anthropic_api_key or os.environ.get("ANTHROPIC_AUTH_TOKEN") or _profile_exists())


def make_client(settings: Settings) -> anthropic.Anthropic | None:
    if not claude_configured(settings):
        return None
    key = settings.anthropic_api_key
    kwargs = {"api_key": key.get_secret_value()} if key else {}
    return anthropic.Anthropic(timeout=120.0, max_retries=2, **kwargs)


def status(settings: Settings) -> AdvisorStatus:
    configured = claude_configured(settings)
    use_claude = settings.advisor_mode == "claude" or (settings.advisor_mode == "auto" and configured)
    notes = [
        "Both modes answer only from the same read-only tools over stored results, and every answer is "
        "checked: citations must be ids a tool returned, numbers must appear in a tool result.",
        "Offline mode is deterministic and understands a fixed set of question types; it refuses the rest.",
    ]
    if not configured:
        notes.append(
            "No Claude API credentials found: set ANTHROPIC_API_KEY (or run `ant auth login`) to enable "
            "the Claude advisor."
        )
    return AdvisorStatus(
        claude_configured=configured,
        model=settings.advisor_model,
        default_mode="claude" if use_claude and configured else "offline",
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
) -> AdvisorAnswer:
    started = time.perf_counter()
    requested = mode or settings.advisor_mode
    tb = Toolbox(con, dataset_id)
    text: str | None = None
    model: str | None = None
    fallback: str | None = None
    revisions, trace = 0, []
    if requested != "offline":
        client = client or make_client(settings)
        if client is None:
            fallback = NO_CREDENTIALS
        else:
            try:
                result = agent.run(client, tb, question, settings.advisor_model, settings.advisor_max_turns)
                text, model, revisions, trace = result.text, result.model, result.revisions, result.trace
            except (anthropic.APIError, agent.AdvisorError) as exc:
                reason = f"{type(exc).__name__}: {_short(exc)}"
                fallback = f"Claude advisor unavailable ({reason}); answered offline"
                tb = Toolbox(con, dataset_id)
    if text is None:
        text = offline.answer(tb, question)
    grounding, citations = check(text, tb.citations, tb.outputs)
    return AdvisorAnswer(
        dataset_id=dataset_id,
        question=question,
        mode="claude" if model else "offline",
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


def _short(exc: Exception) -> str:
    msg = getattr(exc, "message", None) or str(exc)
    return msg.splitlines()[0][:200] if msg else "no detail"

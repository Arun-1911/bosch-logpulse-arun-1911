"""Advisor on the synthetic OpenStack pipeline: offline answers, the Claude loop over a mocked HTTP
transport (the real SDK serialises requests and parses responses), refusals and the API."""

import json

import anthropic
import httpx
import httpx2
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from logpulse.advisor.agent import FALLBACK_BETA
from logpulse.advisor.grounding import REFUSAL
from logpulse.advisor.service import ask
from logpulse.api.app import create_app
from logpulse.cli import app as cli
from logpulse.config import get_settings
from logpulse.evaluation.correlation import evaluate_correlation
from logpulse.evaluation.detection import evaluate_detection
from logpulse.evaluation.prediction import evaluate_prediction
from logpulse.evaluation.rca import evaluate_rca
from logpulse.prediction.pipeline import predict_dataset
from logpulse.storage import db
from tests.integration.test_rca import add_split_build, run_pipeline
from tests.synthetic import write_openstack

pytestmark = pytest.mark.integration

QUESTIONS = [
    "Give me a summary",
    "What are the worst incidents?",
    "What caused the problems?",
    "What should we do?",
    "What is the risk of a slow build?",
    "What is the probability of failure?",
    "How accurate is the anomaly detection?",
    "How reliable are the root causes?",
    "Show me the anomalies",
    'Which templates contain "Creating image"?',
]


@pytest.fixture(autouse=True)
def no_credentials(monkeypatch, tmp_path):
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GROQ_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "no-profile"))


@pytest.fixture(scope="module")
def stored(tmp_path_factory):
    from logpulse.config import Settings

    settings = Settings(data_dir=tmp_path_factory.mktemp("adv") / "data", _env_file=None)
    write_openstack(settings.raw_dir / "openstack")
    add_split_build(settings.raw_dir / "openstack")
    run_pipeline(settings, "openstack")
    predict_dataset("openstack", settings)
    for evaluate in (evaluate_detection, evaluate_correlation, evaluate_prediction, evaluate_rca):
        evaluate("openstack", settings)
    with db.session(settings.db_path, read_only=True) as con:
        top = db.first(
            con.execute("SELECT incident_id FROM root_causes WHERE explained ORDER BY incident_id")
        )[0]
    return settings, top


def _ask(settings, question, **kw):
    with db.session(settings.db_path, read_only=True) as con:
        return ask(con, settings, "openstack", question, **kw)


def test_offline_answers_are_grounded_and_cite_real_items(stored):
    settings, _ = stored
    with db.session(settings.db_path, read_only=True) as con:
        incidents = {r[0] for r in con.execute("SELECT incident_id FROM incidents").fetchall()}
    for q in QUESTIONS:
        a = _ask(settings, q, mode="offline")
        assert a.mode == "offline" and a.model is None and not a.refused, (q, a.answer)
        assert a.grounding.passed and a.grounding.cited > 0, (q, a.grounding, a.answer)
        assert a.tool_calls and all(c.ok for c in a.tool_calls)
        for c in a.citations:
            if c.kind == "incident":
                assert c.ref in incidents


def test_offline_incident_answer_lists_hypotheses_alternatives_and_actions(stored):
    settings, top = stored
    a = _ask(settings, f"Why did {top.lower()} happen?", mode="offline")
    assert a.grounding.passed and [c.tool for c in a.tool_calls] == ["get_incident"]
    kinds = {c.kind for c in a.citations}
    assert {"incident", "anomaly", "hypothesis", "recommendation"} <= kinds
    assert "Checked and ruled out" in a.answer
    assert "neither p nor the share of the ranking score is the probability" in a.answer
    assert _ask(settings, f"Why did {top} happen?", mode="offline").answer == a.answer  # deterministic


@pytest.mark.parametrize(
    ("question", "reason"),
    [
        ("What is the CPU usage on the compute nodes?", "no CPU"),
        ("How does this compare with BGL?", "never pools"),
        ("What's the weather like?", "I can answer questions about"),
        ("Why did INC-0999 happen?", "No incident 'INC-0999'"),
    ],
)
def test_offline_refuses_what_the_results_cannot_answer(stored, question, reason):
    a = _ask(stored[0], question, mode="offline")
    assert a.refused and a.answer.startswith(REFUSAL) and reason in a.answer
    assert a.grounding.passed and a.citations == []


def test_missing_evaluation_is_said_not_invented(stored):
    a = _ask(stored[0], "How accurate is the template parsing?", mode="offline")
    assert a.refused and "evaluate-templates" in a.answer


# --- Claude agent over a mocked HTTP transport -----------------------------------------------------


def _message(content, stop_reason, model="claude-opus-5-5"):
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }


def _tool_use(tid, name, args):
    return {"type": "tool_use", "id": tid, "name": name, "input": args}


class FakeApi:
    """Plays scripted Messages API responses and records the requests the SDK sent."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[dict] = []
        self.headers: list[dict] = []

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        self.headers.append(dict(request.headers))
        status, body = self.responses.pop(0)
        return httpx2.Response(status, json=body)

    def client(self) -> anthropic.Anthropic:
        http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(self.handler))
        return anthropic.Anthropic(api_key="test-key", http_client=http, max_retries=0)


def test_claude_loop_runs_tools_and_answers_with_checked_citations(stored):
    settings, top = stored
    api = FakeApi(
        (
            200,
            _message(
                [
                    _tool_use("tu_1", "get_incident", {"incident_id": top}),
                    _tool_use("tu_2", "dataset_summary", {}),
                ],
                "tool_use",
            ),
        ),
        (
            200,
            _message([{"type": "text", "text": f"{top} is a slow VM build [incident:{top}]."}], "end_turn"),
        ),
    )
    a = _ask(settings, f"Why did {top} happen?", mode="claude", client=api.client())
    assert a.mode == "claude" and a.model == "claude-opus-5-5" and a.fallback_reason is None
    assert [c.tool for c in a.tool_calls] == ["get_incident", "dataset_summary"]
    first, second = api.requests
    assert first["model"] == settings.advisor_model and first["fallbacks"] == "default"
    assert first["output_config"] == {"effort": "medium"} and "OpenStack" in first["system"]
    assert all(t["strict"] for t in first["tools"]) and len(first["tools"]) == 8
    assert FALLBACK_BETA in api.headers[0]["anthropic-beta"]
    results = second["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["tu_1", "tu_2"]
    assert json.loads(results[0]["content"])["incident"]["cite"] == f"incident:{top}"
    assert a.grounding.passed and [c.id for c in a.citations] == [f"incident:{top}"]


def _list_then(top, *texts):
    listing = _tool_use("tu_1", "list_incidents", {"severity": None, "explained_only": False, "limit": 3})
    return FakeApi(
        (200, _message([listing], "tool_use")),
        *[(200, _message([{"type": "text", "text": t}], "end_turn")) for t in texts],
    )


def test_invented_citation_and_number_are_flagged_after_one_repair(stored):
    settings, top = stored
    bad = f"42 builds failed [incident:{top}] [incident:INC-0999]."
    api = _list_then(top, bad, bad)
    a = _ask(settings, "What failed?", mode="claude", client=api.client())
    assert a.mode == "claude" and a.revisions == 1
    assert a.trace == ["claude", "tools", "claude", "check", "repair", "claude", "check"]
    assert not a.grounding.passed
    assert a.grounding.invalid_citations == ["incident:INC-0999"]
    assert a.grounding.unsupported_numbers == ["42"]
    assert [c.id for c in a.citations] == [f"incident:{top}"]


def test_a_failed_answer_goes_back_with_its_problems_and_the_fix_passes(stored):
    settings, top = stored
    api = _list_then(
        top, "42 builds failed [incident:INC-0999].", f"{top} is the first incident [incident:{top}]."
    )
    a = _ask(settings, "What failed?", mode="claude", client=api.client())
    assert a.grounding.passed and a.revisions == 1 and a.answer.startswith(top)
    note = api.requests[2]["messages"][-1]
    assert note["role"] == "user" and "incident:INC-0999" in note["content"] and "42" in note["content"]
    assert api.requests[2]["messages"][:-1] == [*api.requests[1]["messages"], api.requests[2]["messages"][-2]]
    assert len(api.requests) == 3


def test_a_grounded_answer_is_not_sent_back(stored):
    settings, top = stored
    api = _list_then(top, f"{top} is the first incident [incident:{top}].")
    a = _ask(settings, "What failed?", mode="claude", client=api.client())
    assert a.grounding.passed and a.revisions == 0 and len(api.requests) == 2


def test_tool_errors_go_back_to_the_model_flagged(stored):
    settings, _ = stored
    api = FakeApi(
        (200, _message([_tool_use("tu_1", "get_incident", {"incident_id": "INC-0999"})], "tool_use")),
        (200, _message([{"type": "text", "text": f"{REFUSAL}: there is no incident INC-0999."}], "end_turn")),
    )
    a = _ask(settings, "Why did INC-0999 happen?", mode="claude", client=api.client())
    result = api.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True and "No incident" in result["content"]
    assert a.refused and a.grounding.passed and not a.tool_calls[0].ok


def test_model_refusal_is_reported_as_refusal(stored):
    api = FakeApi((200, _message([], "refusal")))
    a = _ask(stored[0], "Something", mode="claude", client=api.client())
    assert a.mode == "claude" and a.refused and "declined" in a.answer


def test_api_failure_falls_back_to_offline(stored):
    settings, _ = stored
    api = FakeApi((401, {"type": "error", "error": {"type": "authentication_error", "message": "bad key"}}))
    a = _ask(settings, "Give me a summary", mode="auto", client=api.client())
    assert a.mode == "offline" and "AuthenticationError" in a.fallback_reason
    assert a.grounding.passed and [c.tool for c in a.tool_calls] == ["dataset_summary", "list_incidents"]


def test_without_credentials_auto_mode_answers_offline_and_says_why(stored):
    a = _ask(stored[0], "Give me a summary")
    assert a.mode == "offline" and "No Claude or Groq credentials" in a.fallback_reason


def test_api_ask_and_status(stored):
    settings, top = stored
    app = create_app(settings)
    c = TestClient(app)
    status = c.get("/api/advisor/status").json()
    assert status["claude_configured"] is False and status["default_mode"] == "offline"
    assert len(status["tools"]) == 8
    r = c.post("/api/advisor/ask", json={"dataset_id": "openstack", "question": f"Why did {top} happen?"})
    body = r.json()
    assert r.status_code == 200 and body["mode"] == "offline" and body["grounding"]["passed"]
    assert c.post("/api/advisor/ask", json={"dataset_id": "openstack", "question": ""}).status_code == 422
    assert c.post("/api/advisor/ask", json={"dataset_id": "nope", "question": "hello"}).status_code == 404
    assert (
        c.post("/api/advisor/ask", json={"dataset_id": "openstack", "question": "hi", "x": 1}).status_code
        == 422
    )
    api = FakeApi((200, _message([{"type": "text", "text": f"{REFUSAL}: test."}], "end_turn")))
    app.state.advisor_client = api.client()
    body = c.post(
        "/api/advisor/ask", json={"dataset_id": "openstack", "question": "anything", "mode": "claude"}
    ).json()
    assert body["mode"] == "claude" and body["refused"]


def test_cli_ask(stored, monkeypatch):
    settings, top = stored
    monkeypatch.setenv("LOGPULSE_DATA_DIR", str(settings.data_dir))
    get_settings.cache_clear()
    try:
        r = CliRunner().invoke(cli, ["ask", "openstack", f"Why did {top} happen?", "--mode", "offline"])
        assert r.exit_code == 0 and "grounding passed" in r.output and f"[incident:{top}]" in r.output
        assert CliRunner().invoke(cli, ["ask", "openstack", "x", "--mode", "nope"]).exit_code == 2
    finally:
        get_settings.cache_clear()


# --- Groq (OpenAI-compatible chat completions) over a mocked transport ---


def _choice(message, finish):
    return {
        "id": "c1",
        "model": "openai/gpt-oss-120b",
        "choices": [{"message": message, "finish_reason": finish}],
    }


def _fn_call(cid, name, args):
    raw = args if isinstance(args, str) else json.dumps(args)
    return {"id": cid, "type": "function", "function": {"name": name, "arguments": raw}}


class FakeGroq:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[dict] = []
        self.headers: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        self.headers.append(dict(request.headers))
        status, body, *headers = self.responses.pop(0)
        return httpx.Response(status, json=body, headers=headers[0] if headers else None)

    def http(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))


def _with_groq_key(settings):
    from pydantic import SecretStr

    return settings.model_copy(update={"groq_api_key": SecretStr("test-groq-key")})


def test_groq_loop_runs_tools_and_answers_with_checked_citations(stored):
    settings, top = stored
    api = FakeGroq(
        (
            200,
            _choice(
                {
                    "role": "assistant",
                    "content": None,
                    "reasoning": "thinking...",
                    "tool_calls": [_fn_call("call_1", "get_incident", {"incident_id": top})],
                },
                "tool_calls",
            ),
        ),
        (
            200,
            _choice({"role": "assistant", "content": f"{top} is a slow VM build [incident:{top}]."}, "stop"),
        ),
    )
    a = _ask(_with_groq_key(settings), f"Why did {top} happen?", mode="auto", http=api.http())
    assert a.mode == "groq" and a.model == "openai/gpt-oss-120b" and a.fallback_reason is None
    assert a.grounding.passed and [c.id for c in a.citations] == [f"incident:{top}"]
    assert a.trace == ["groq", "tools", "groq", "check"]
    first, second = api.requests
    assert api.headers[0]["authorization"] == "Bearer test-groq-key"
    assert first["model"] == "openai/gpt-oss-120b" and first["messages"][0]["role"] == "system"
    assert "OpenStack" in first["messages"][0]["content"] and len(first["tools"]) == 8
    assert all(
        t["type"] == "function" and t["function"]["parameters"]["type"] == "object" for t in first["tools"]
    )
    echoed, result = second["messages"][-2:]
    assert "reasoning" not in echoed and echoed["tool_calls"][0]["id"] == "call_1"
    assert result["role"] == "tool" and result["tool_call_id"] == "call_1"
    assert json.loads(result["content"])["incident"]["cite"] == f"incident:{top}"


def test_groq_failed_answer_is_repaired_and_bad_arguments_go_back_as_errors(stored):
    settings, top = stored
    api = FakeGroq(
        (
            200,
            _choice(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [_fn_call("c1", "get_incident", "{not json")],
                },
                "tool_calls",
            ),
        ),
        (200, _choice({"role": "assistant", "content": "42 builds failed [incident:INC-0999]."}, "stop")),
        (
            200,
            _choice(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        _fn_call(
                            "c2", "list_incidents", {"severity": None, "explained_only": False, "limit": 3}
                        )
                    ],
                },
                "tool_calls",
            ),
        ),
        (
            200,
            _choice(
                {"role": "assistant", "content": f"{top} is the first incident [incident:{top}]."}, "stop"
            ),
        ),
    )
    a = _ask(_with_groq_key(settings), "What failed?", mode="groq", http=api.http())
    assert a.mode == "groq" and a.grounding.passed and a.revisions == 1
    assert api.requests[1]["messages"][-1] == {
        "role": "tool",
        "tool_call_id": "c1",
        "content": "Error: tool arguments must be a JSON object",
    }
    note = api.requests[2]["messages"][-1]
    assert note["role"] == "user" and "incident:INC-0999" in note["content"] and "42" in note["content"]


def test_groq_errors_and_missing_key_fall_back_to_offline(stored):
    settings, _ = stored
    msg = "Rate limit reached for model `m` in organization `org_01abc` service tier `on_demand`"
    api = FakeGroq((429, {"error": {"message": msg, "type": "tokens"}}))
    a = _ask(_with_groq_key(settings), "Give me a summary", mode="groq", http=api.http())
    assert a.mode == "offline" and a.grounding.passed
    assert a.fallback_reason.startswith(
        "Groq advisor unavailable (AdvisorError: HTTP 429: Rate limit reached for model `m` service tier"
    )
    assert "org_01abc" not in a.fallback_reason
    b = _ask(settings, "Give me a summary", mode="groq")
    assert b.mode == "offline" and "No Groq API key" in b.fallback_reason


def test_status_reports_groq_as_default_when_only_groq_is_configured(stored):
    from logpulse.advisor.service import status

    st = status(_with_groq_key(stored[0]))
    assert st.groq_configured and not st.claude_configured and st.default_mode == "groq"
    assert st.groq_model == "openai/gpt-oss-120b"


def test_groq_waits_out_a_short_rate_limit_and_gives_up_on_a_long_one(stored):
    from logpulse.advisor.agent import run_provider
    from logpulse.advisor.openai_compat import OpenAICompatProvider
    from logpulse.advisor.tools import Toolbox

    settings, top = stored
    limited = {"error": {"message": "Rate limit reached"}}
    answer = _choice(
        {"role": "assistant", "content": "I can't answer that from the stored results: no CPU data."}, "stop"
    )
    slept: list[float] = []
    with db.session(settings.db_path, read_only=True) as con:
        api = FakeGroq((429, limited, {"retry-after": "2"}), (200, answer))
        p = OpenAICompatProvider(api.http(), "https://x/v1", "k", "m", "openstack", sleep=slept.append)
        run = run_provider(p, Toolbox(con, "openstack"), "CPU?", 4)
        assert run.text.startswith("I can't answer") and slept == [2.5] and len(api.requests) == 2

        api = FakeGroq((429, limited, {"retry-after": "120"}))
        p = OpenAICompatProvider(api.http(), "https://x/v1", "k", "m", "openstack", sleep=slept.append)
        with pytest.raises(Exception, match="HTTP 429"):
            run_provider(p, Toolbox(con, "openstack"), "CPU?", 4)
        assert slept == [2.5] and len(api.requests) == 1


def test_groq_text_is_normalised_to_ascii_dates_and_citation_brackets():
    from logpulse.advisor.openai_compat import normalise

    assert normalise("from 2017‑05‑14 【incident:INC-0003】") == "from 2017-05-14 [incident:INC-0003]"

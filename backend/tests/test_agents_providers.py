"""Provider abstraction, structured outputs, agent schemas and failure handling."""

import time
from types import SimpleNamespace

import pytest
from pydantic import BaseModel, ValidationError

from app.agents.llm.base import LLMError, LLMProvider, extract_json, inline_schema
from app.agents.llm.providers import AnthropicProvider, MockProvider, get_provider
from app.core.config import Settings
from app.schemas.agents import CreativeOutput, StrategistOutput


class Small(BaseModel):
    answer: int


class FlakyProvider(LLMProvider):
    name, model = "flaky", "flaky-1"

    def __init__(self, responses):
        self.responses = list(responses)
        self.feedback_seen = []

    def _call(self, *, task, system, prompt, schema, context, feedback):
        self.feedback_seen.append(feedback)
        return self.responses.pop(0), {}


def test_retry_with_validation_feedback():
    p = FlakyProvider([{"answer": "not a number"}, {"answer": 42}])
    r = p.generate(task="t", system="s", prompt="p", schema=Small, context={})
    assert r.data.answer == 42 and r.attempts == 2
    assert p.feedback_seen[0] is None and "validation" in p.feedback_seen[1]


def test_invalid_twice_raises():
    p = FlakyProvider([{"answer": "x"}, {"nope": 1}])
    with pytest.raises(LLMError):
        p.generate(task="t", system="s", prompt="p", schema=Small, context={})


def test_extract_json_handles_fences():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Here you go: {"a": 2}') == {"a": 2}


def test_inline_schema_has_no_refs():
    s = inline_schema(StrategistOutput)
    assert "$ref" not in str(s) and "$defs" not in s


def test_provider_selection_falls_back_to_mock_without_key():
    assert isinstance(get_provider(Settings(llm_provider="anthropic", anthropic_api_key=None)), MockProvider)
    assert isinstance(get_provider(Settings(llm_provider="openai", openai_api_key=None)), MockProvider)


def test_api_key_is_secret():
    s = Settings(llm_provider="anthropic", anthropic_api_key="sk-test-123")
    assert "sk-test-123" not in repr(s) and "sk-test-123" not in str(s.model_dump())


def test_anthropic_adapter_uses_forced_tool_call(monkeypatch):
    captured = {}

    class FakeMessages:
        def create(self, **kw):
            captured.update(kw)
            block = SimpleNamespace(type="tool_use", input={"answer": 7})
            return SimpleNamespace(content=[block], usage=SimpleNamespace(input_tokens=10, output_tokens=5))

    p = AnthropicProvider(Settings(llm_provider="anthropic", anthropic_api_key="sk-test"))
    p.client = SimpleNamespace(messages=FakeMessages())
    r = p.generate(task="t", system="sys", prompt="hello", schema=Small, context={})
    assert r.data.answer == 7 and r.provider == "anthropic"
    assert captured["tool_choice"] == {"type": "tool", "name": "submit_output"}
    assert captured["tools"][0]["input_schema"]["properties"]["answer"]["type"] == "integer"


def test_creative_schema_enforces_counts():
    good = {"hooks": ["a"] * 5, "headlines": ["h"] * 3, "ctas": ["c"] * 3,
            "ad_copies": [{"headline": "h", "body": "b", "cta": "c"}] * 2,
            "landing_page": {"headline": "h", "subheadline": "s", "bullets": ["1", "2", "3"], "cta": "c"},
            "messaging_improvements": ["m"]}
    CreativeOutput.model_validate(good)
    with pytest.raises(ValidationError):
        CreativeOutput.model_validate({**good, "hooks": ["a"] * 4})


def test_agent_timeout_marks_run_failed(client, seeded, monkeypatch):
    from app.agents import base as agent_base
    from app.core.config import get_settings

    class Slow(MockProvider):
        def generate(self, **kw):
            time.sleep(1.5)
            return super().generate(**kw)

    monkeypatch.setattr(agent_base, "get_provider", lambda: Slow())
    monkeypatch.setattr(get_settings(), "agent_timeout_seconds", 0.3)
    r = client.post("/api/agents/analyze", json={})
    assert r.status_code == 504 and r.json()["error"]["code"] == "agent_timeout"
    run = client.get("/api/agents/runs?agent=analyst").json()["items"][0]
    assert run["status"] == "failed" and "Timed out" in run["error"]


def test_agent_invalid_output_is_rejected(client, seeded, monkeypatch):
    from app.agents import base as agent_base

    class Broken(MockProvider):
        def _call(self, **kw):
            return {"diagnosis": "x"}, {}  # missing required fields every time

    monkeypatch.setattr(agent_base, "get_provider", lambda: Broken())
    r = client.post("/api/agents/analyze", json={})
    assert r.status_code == 502 and r.json()["error"]["code"] == "agent_failure"
    detail = client.get(f"/api/agents/runs/{r.json()['error']['details']['run_id']}").json()
    assert detail["status"] == "failed" and detail["output"] is None


def test_openrouter_uses_openai_compatible_client():
    from app.agents.llm.providers import OpenAIProvider

    s = Settings(llm_provider="openrouter", openrouter_api_key="sk-or-test", openrouter_model="vendor/model")
    p = get_provider(s)
    assert isinstance(p, OpenAIProvider) and p.name == "openrouter" and p.model == "vendor/model"
    assert str(p.client.base_url).startswith("https://openrouter.ai/api/v1")
    assert isinstance(get_provider(Settings(llm_provider="openrouter")), MockProvider)  # no key -> mock

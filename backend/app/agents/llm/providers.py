"""Concrete providers: Anthropic (Claude), OpenAI, and a deterministic mock."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel

from app.agents.llm.base import LLMError, LLMProvider, extract_json, inline_schema
from app.core.config import Settings, get_settings


class AnthropicProvider(LLMProvider):
    """Claude via the Messages API. Structured output is obtained by forcing a
    single tool call whose input schema is the agent's Pydantic schema."""

    name = "anthropic"

    def __init__(self, settings: Settings):
        import anthropic

        assert settings.anthropic_api_key is not None
        self.client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key.get_secret_value(), timeout=settings.agent_timeout_seconds,
            max_retries=2,
        )
        self.model = settings.anthropic_model
        self.max_tokens = settings.llm_max_tokens
        self.temperature = settings.llm_temperature

    def _call(self, *, task, system, prompt, schema, context, feedback):
        messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
        if feedback:
            messages.append({"role": "assistant", "content": "I will correct the output."})
            messages.append({"role": "user", "content": feedback})
        tool = {
            "name": "submit_output",
            "description": f"Submit the structured {schema.__name__} for task '{task}'.",
            "input_schema": inline_schema(schema),
        }
        try:
            resp = self.client.messages.create(
                model=self.model, max_tokens=self.max_tokens, temperature=self.temperature, system=system,
                messages=messages, tools=[tool], tool_choice={"type": "tool", "name": "submit_output"},
            )
        except Exception as exc:  # network / API errors
            raise LLMError(f"Anthropic API error: {type(exc).__name__}: {str(exc)[:300]}") from exc
        for block in resp.content:
            if getattr(block, "type", None) == "tool_use":
                usage = {"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
                return block.input, usage
        raise LLMError("Claude did not return a tool call.")


class OpenAIProvider(LLMProvider):
    """OpenAI Chat Completions. Also used for OpenRouter, which exposes the same API."""

    name = "openai"

    def __init__(self, settings: Settings, *, openrouter: bool = False):
        import openai

        if openrouter:
            assert settings.openrouter_api_key is not None
            self.name = "openrouter"
            self.client = openai.OpenAI(
                api_key=settings.openrouter_api_key.get_secret_value(), base_url=settings.openrouter_base_url,
                timeout=settings.agent_timeout_seconds, max_retries=2,
                default_headers={"X-Title": "GrowthPilot AI"},
            )
            self.model = settings.openrouter_model
        else:
            assert settings.openai_api_key is not None
            self.client = openai.OpenAI(api_key=settings.openai_api_key.get_secret_value(),
                                        timeout=settings.agent_timeout_seconds, max_retries=2)
            self.model = settings.openai_model
        self.max_tokens = settings.llm_max_tokens
        self.temperature = settings.llm_temperature

    def _call(self, *, task, system, prompt, schema, context, feedback):
        sys = (system + "\n\nReturn ONLY a JSON object that validates against this JSON schema:\n"
               + json.dumps(inline_schema(schema)))
        messages = [{"role": "system", "content": sys}, {"role": "user", "content": prompt}]
        if feedback:
            messages.append({"role": "user", "content": feedback})
        try:
            resp = self.client.chat.completions.create(
                model=self.model, messages=messages, response_format={"type": "json_object"},
                max_tokens=self.max_tokens, temperature=self.temperature,
            )
        except Exception as exc:
            raise LLMError(f"{self.name} API error: {type(exc).__name__}: {str(exc)[:300]}") from exc
        content = resp.choices[0].message.content or ""
        usage = {"input_tokens": getattr(resp.usage, "prompt_tokens", None),
                 "output_tokens": getattr(resp.usage, "completion_tokens", None)}
        return extract_json(content), usage


class MockProvider(LLMProvider):
    """Deterministic provider for development, CI and demos without API keys.

    It does not call any model. It builds responses from the same structured
    context the real model receives (the deterministic fact sheet, retrieved
    lessons, brand voice, ...) using rule-based templates, so the output is
    grounded and reproducible. Runs are always labelled provider='mock'.
    """

    name = "mock"
    model = "mock-deterministic-v1"

    def _call(self, *, task, system, prompt, schema: type[BaseModel], context, feedback):
        from app.agents.llm import mock_responses

        builder = getattr(mock_responses, f"build_{task}", None)
        if builder is None:
            raise LLMError(f"Mock provider has no responder for task '{task}'.")
        return builder(context), {"input_tokens": 0, "output_tokens": 0}


def get_provider(settings: Settings | None = None) -> LLMProvider:
    settings = settings or get_settings()
    selected = settings.effective_llm_provider
    if selected == "anthropic":
        return AnthropicProvider(settings)
    if selected == "openai":
        return OpenAIProvider(settings)
    if selected == "openrouter":
        return OpenAIProvider(settings, openrouter=True)
    return MockProvider()

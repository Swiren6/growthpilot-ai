"""Provider abstraction.

Every provider takes a system prompt, a user prompt and a Pydantic schema and
returns a *validated* instance of that schema. Providers never execute
anything an LLM returns; the result is plain data.
"""

from __future__ import annotations

import copy
import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


@dataclass
class LLMResult:
    data: BaseModel
    provider: str
    model: str
    attempts: int = 1
    usage: dict[str, Any] = field(default_factory=dict)


class LLMError(Exception):
    pass


def inline_schema(model: type[BaseModel]) -> dict:
    """JSON schema with all $refs inlined (some APIs handle $defs poorly)."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                return resolve(copy.deepcopy(defs[name]))
            return {k: resolve(v) for k, v in node.items()}
        if isinstance(node, list):
            return [resolve(v) for v in node]
        return node

    return resolve(schema)


def extract_json(text: str) -> Any:
    """Parse JSON from a model response, tolerating ``` fences."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    start = min([i for i in (t.find("{"), t.find("[")) if i >= 0], default=-1)
    if start > 0:
        t = t[start:]
    return json.loads(t)


class LLMProvider(ABC):
    name: str = "base"
    model: str = "n/a"
    max_attempts: int = 2

    def generate(self, *, task: str, system: str, prompt: str, schema: type[T], context: dict) -> LLMResult:
        """Call the model and validate; retry once with the validation error."""
        feedback: str | None = None
        last_error: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                raw, usage = self._call(task=task, system=system, prompt=prompt, schema=schema, context=context,
                                        feedback=feedback)
                data = schema.model_validate(raw)
                return LLMResult(data=data, provider=self.name, model=self.model, attempts=attempt, usage=usage)
            except ValidationError as exc:
                last_error = exc
                feedback = (
                    "Your previous output failed schema validation. Fix these errors and return the full object:\n"
                    + json.dumps(exc.errors(include_url=False, include_input=False), default=str)[:3000]
                )
                logger.warning("%s output failed validation (attempt %s): %s", task, attempt, exc.error_count())
            except (json.JSONDecodeError, LLMError) as exc:
                last_error = exc
                feedback = f"Your previous output was not valid JSON ({exc}). Return only the JSON object."
        raise LLMError(f"{self.name} failed to produce valid {schema.__name__}: {last_error}")

    @abstractmethod
    def _call(self, *, task: str, system: str, prompt: str, schema: type[BaseModel], context: dict,
              feedback: str | None) -> tuple[Any, dict]:
        """Return (raw_json_object, usage)."""

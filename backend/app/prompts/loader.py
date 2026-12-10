"""Load versioned prompt templates from Markdown files.

File format:
    version: <semver>
    ---system---
    <system prompt>
    ---user---
    <user prompt with {{placeholders}}>
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PROMPT_DIR = Path(__file__).parent
_VAR = re.compile(r"\{\{\s*(\w+)\s*\}\}")


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    version: str
    system: str
    user: str

    def render(self, **values: object) -> tuple[str, str]:
        def sub(m: re.Match) -> str:
            key = m.group(1)
            if key not in values:
                raise KeyError(f"Prompt '{self.name}' needs a value for '{key}'")
            v = values[key]
            return v if isinstance(v, str) else json.dumps(v, indent=1, default=str)

        return _VAR.sub(sub, self.system), _VAR.sub(sub, self.user)


@lru_cache
def load_prompt(name: str) -> PromptTemplate:
    text = (PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8")
    header, rest = text.split("---system---", 1)
    system, user = rest.split("---user---", 1)
    version = re.search(r"version:\s*(\S+)", header).group(1)  # type: ignore[union-attr]
    return PromptTemplate(name=name, version=version, system=system.strip(), user=user.strip())

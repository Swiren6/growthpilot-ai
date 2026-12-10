"""Shared agent runtime: provider call with timeout, run logging, validation."""

from __future__ import annotations

import concurrent.futures
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, ClassVar

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agents.llm.base import LLMError, LLMProvider
from app.agents.llm.providers import get_provider
from app.core.config import get_settings
from app.core.errors import AgentFailure, AgentTimeout
from app.database.base import utcnow
from app.models import AgentRun
from app.prompts.loader import load_prompt

logger = logging.getLogger(__name__)
_EXECUTOR = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="agent")


@dataclass
class RunLog:
    entries: list[dict] = field(default_factory=list)
    _t0: float = field(default_factory=time.monotonic)

    def add(self, message: str, level: str = "info", **data: Any) -> None:
        self.entries.append({"t_ms": int((time.monotonic() - self._t0) * 1000), "level": level,
                             "message": message, **({"data": data} if data else {})})


class BaseAgent:
    """An agent = prompt template + output schema + context builder."""

    name: ClassVar[str]
    task: ClassVar[str]
    prompt_name: ClassVar[str]
    output_schema: ClassVar[type[BaseModel]]
    description: ClassVar[str] = ""

    def __init__(self, provider: LLMProvider | None = None):
        self.provider = provider or get_provider()

    def call_llm(self, db: Session, *, context: dict, prompt_values: dict, autonomy_level: int,
                 input_summary: str, campaign_id: uuid.UUID | None = None,
                 run_input: dict | None = None) -> tuple[AgentRun, BaseModel, RunLog]:
        settings = get_settings()
        prompt = load_prompt(self.prompt_name)
        log = RunLog()
        run = AgentRun(agent_name=self.name, status="running", provider=self.provider.name,
                       model=self.provider.model, prompt_version=prompt.version, autonomy_level=autonomy_level,
                       campaign_id=campaign_id, input_summary=input_summary[:2000], input=run_input or {},
                       logs=[])
        db.add(run)
        db.commit()
        log.add(f"Started {self.name} with provider={self.provider.name} model={self.provider.model} "
                f"prompt={self.prompt_name}@{prompt.version}")
        start = time.monotonic()
        try:
            system, user = prompt.render(**prompt_values)
            log.add("Prompt rendered", chars=len(system) + len(user))
            future = _EXECUTOR.submit(self.provider.generate, task=self.task, system=system, prompt=user,
                                      schema=self.output_schema, context=context)
            result = future.result(timeout=settings.agent_timeout_seconds)
            log.add("Structured output validated", attempts=result.attempts, usage=result.usage)
            return run, result.data, log
        except concurrent.futures.TimeoutError as exc:
            log.add(f"Timed out after {settings.agent_timeout_seconds}s", level="error")
            self._fail(db, run, log, start, f"Timed out after {settings.agent_timeout_seconds}s")
            raise AgentTimeout(f"{self.name} timed out.", {"run_id": str(run.id)}) from exc
        except LLMError as exc:
            log.add(str(exc), level="error")
            self._fail(db, run, log, start, str(exc))
            raise AgentFailure(f"{self.name} failed to produce a valid result.", {"run_id": str(run.id)}) from exc
        finally:
            run.duration_ms = int((time.monotonic() - start) * 1000)

    def finish(self, db: Session, run: AgentRun, log: RunLog, output: dict, output_summary: str) -> AgentRun:
        log.add("Run completed")
        run.status = "succeeded"
        run.output = output
        run.output_summary = output_summary[:2000]
        run.logs = log.entries
        run.finished_at = utcnow()
        db.commit()
        return run

    @staticmethod
    def _fail(db: Session, run: AgentRun, log: RunLog, start: float, error: str) -> None:
        run.status = "failed"
        run.error = error[:2000]
        run.logs = log.entries
        run.finished_at = utcnow()
        run.duration_ms = int((time.monotonic() - start) * 1000)
        db.commit()

"""Environment-based application configuration.

All settings are read from environment variables (or a local `.env` file).
API keys are only ever read here, on the server, and are never returned by any
endpoint or sent to the frontend.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "GrowthPilot AI"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://growthpilot:growthpilot@localhost:5432/growthpilot"

    # --- LLM providers -----------------------------------------------------
    llm_provider: Literal["mock", "anthropic", "openai", "openrouter"] = "mock"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-sonnet-5-5"
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-4o-mini"
    # OpenRouter: one key, many models (OpenAI-compatible API). Model IDs: https://openrouter.ai/models
    openrouter_api_key: SecretStr | None = None
    openrouter_model: str = "anthropic/claude-sonnet-4.5"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_max_tokens: int = 4096
    llm_temperature: float = 0.3

    # --- Reliability / security --------------------------------------------
    agent_timeout_seconds: float = Field(default=60.0, gt=0, le=600)
    rate_limit_per_minute: int = Field(default=30, ge=1)
    max_upload_mb: float = Field(default=5.0, gt=0, le=50)
    max_upload_rows: int = Field(default=50_000, ge=1)
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    # --- Autonomy defaults (persisted values in DB take precedence) ----------
    default_autonomy_level: int = Field(default=1, ge=1, le=3)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                import json

                return json.loads(v)
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @property
    def effective_llm_provider(self) -> str:
        """Fall back to the mock provider when the selected provider has no key."""
        if self.llm_provider == "anthropic" and not self.anthropic_api_key:
            return "mock"
        if self.llm_provider == "openai" and not self.openai_api_key:
            return "mock"
        if self.llm_provider == "openrouter" and not self.openrouter_api_key:
            return "mock"
        return self.llm_provider

    @property
    def effective_llm_model(self) -> str:
        return {"anthropic": self.anthropic_model, "openai": self.openai_model,
                "openrouter": self.openrouter_model}.get(self.effective_llm_provider, "mock-deterministic-v1")


@lru_cache
def get_settings() -> Settings:
    return Settings()

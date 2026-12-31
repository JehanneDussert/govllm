# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

import json
from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class GatewaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    litellm_api_key: str
    litellm_base_url: str
    redis_url: str
    default_model: str
    benchmark_models: list[str]
    allowed_origins: list[str]
    # Optional Langfuse tracing (#19): disabled when host or keys are empty
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None
    langfuse_connect_timeout: float = 5.0
    langfuse_read_timeout: float = 15.0

    @field_validator("benchmark_models", "allowed_origins", mode="before")
    @classmethod
    def parse_list(cls, v: str | list) -> list[str]:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                return json.loads(v)
            return [item.strip() for item in v.split(",")]
        return v


class ObservabilitySettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    langfuse_public_key: str
    langfuse_secret_key: str
    langfuse_host: str
    prometheus_url: str
    grafana_url: str
    grafana_service_token: str
    benchmark_models: list[str]
    allowed_origins: list[str]

    @field_validator("benchmark_models", "allowed_origins", mode="before")
    @classmethod
    def parse_list(cls, v: str | list) -> list[str]:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                return json.loads(v)
            return [item.strip() for item in v.split(",")]
        return v


class EvaluationSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    litellm_base_url: str
    litellm_api_key: str
    langfuse_public_key: str
    langfuse_secret_key: str
    langfuse_host: str
    redis_url: str
    arena_db_url: str
    benchmark_models: list[str]
    eval_interval_seconds: int
    allowed_origins: list[str]
    # Ollama API, used to record the digest of the model behind each judge call
    ollama_base_url: str = "http://ollama:11434"
    # Best-effort Langfuse writes (#75): separate connect/read timeouts, in seconds
    langfuse_connect_timeout: float = 5.0
    langfuse_read_timeout: float = 15.0

    @field_validator("benchmark_models", "allowed_origins", mode="before")
    @classmethod
    def parse_list(cls, v: str | list) -> list[str]:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                import json

                return json.loads(v)
            return [item.strip() for item in v.split(",")]
        return v


@lru_cache
def get_gateway_settings() -> GatewaySettings:
    return GatewaySettings()


@lru_cache
def get_observability_settings() -> ObservabilitySettings:
    return ObservabilitySettings()


@lru_cache
def get_evaluation_settings() -> EvaluationSettings:
    return EvaluationSettings()

"""Validated environment settings.

Template rule: config.py is the ONLY module reading os.environ
(pydantic-BaseSettings); everything else receives Settings through the
composition root. See .env.example for the documented values.
"""

from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _split_csv(value: str) -> list[str]:
    """Normalize a comma-separated env value into a clean, lowercased list."""
    return [item.strip().lower() for item in value.split(',') if item.strip()]


class Settings(BaseSettings):
    """Adapter runtime configuration."""

    model_config = SettingsConfigDict(extra='ignore', case_sensitive=False)

    a2a_agent_url: str | None = None
    a2a_agent_transport: str | None = None
    # NoDecode: the env source must not JSON-decode the raw CSV value;
    # the validator below splits it into a host list instead.
    a2a_allowed_hosts: Annotated[list[str], NoDecode] = Field(default_factory=list)
    a2a_timeout_seconds: float | None = Field(default=None, ge=1, le=3600)

    adapter_host: str = '127.0.0.1'
    adapter_port: int = Field(default=10100, ge=1, le=65535)

    log_level: str = 'INFO'
    log_json: bool = False
    git_sha: str = 'unknown'

    @field_validator('a2a_allowed_hosts', mode='before')
    @classmethod
    def _normalize_allowed_hosts(cls, value: str | list[str] | None) -> list[str]:
        """Split the CSV env value into a host list (or pass lists through)."""
        if isinstance(value, str):
            return _split_csv(value)
        if value is None:
            return []
        return value


@lru_cache
def get_settings() -> Settings:
    """Cached Settings factory; also the FastAPI Depends provider."""
    return Settings()

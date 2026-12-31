"""Settings: defaults, env loading, bounds, cache reset."""

import pytest
from pydantic import ValidationError

from ag_ui_adapter.bootstrap import reset_singletons
from ag_ui_adapter.config import Settings, get_settings


def test_defaults() -> None:
    settings = Settings()
    assert settings.a2a_agent_url is None
    assert settings.a2a_allowed_hosts == []
    assert settings.a2a_timeout_seconds is None
    assert settings.adapter_host == '127.0.0.1'
    assert settings.adapter_port == 10100
    assert settings.log_json is False
    assert settings.git_sha == 'unknown'


def test_env_loading(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('A2A_AGENT_URL', 'http://agent:9999')
    monkeypatch.setenv('A2A_ALLOWED_HOSTS', ' Agent.A , other.example ')
    monkeypatch.setenv('A2A_TIMEOUT_SECONDS', '42')
    monkeypatch.setenv('ADAPTER_PORT', '1234')
    settings = Settings()
    assert settings.a2a_agent_url == 'http://agent:9999'
    assert settings.a2a_allowed_hosts == ['agent.a', 'other.example']
    assert settings.a2a_timeout_seconds == 42
    assert settings.adapter_port == 1234


def test_timeout_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('A2A_TIMEOUT_SECONDS', '0')
    with pytest.raises(ValidationError):
        Settings()
    monkeypatch.setenv('A2A_TIMEOUT_SECONDS', '99999')
    with pytest.raises(ValidationError):
        Settings()


def test_extra_env_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('SOME_UNRELATED_VAR', 'x')
    Settings()


def test_settings_cached_until_reset() -> None:
    first = get_settings()
    assert get_settings() is first
    reset_singletons()
    assert get_settings() is not first

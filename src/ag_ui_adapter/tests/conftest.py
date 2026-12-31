"""Shared fixtures: clean environment, reset singletons, live-test gating."""

import os
from collections.abc import Iterator

import pytest

from ag_ui_adapter.bootstrap import reset_singletons

CLEAN_ENV_VARS = (
    'A2A_AGENT_URL',
    'A2A_AGENT_TRANSPORT',
    'A2A_ALLOWED_HOSTS',
    'A2A_TIMEOUT_SECONDS',
    'ADAPTER_HOST',
    'ADAPTER_PORT',
    'LOG_LEVEL',
    'LOG_JSON',
    'GIT_SHA',
)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Isolate every test from ambient environment and cached singletons."""
    for name in CLEAN_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    reset_singletons()
    yield
    reset_singletons()


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Skip live tests unless A2A_LIVE_TARGET is explicitly set (never in CI)."""
    if item.get_closest_marker('live') and not os.environ.get('A2A_LIVE_TARGET'):
        pytest.skip('live A2A test: set A2A_LIVE_TARGET to run')

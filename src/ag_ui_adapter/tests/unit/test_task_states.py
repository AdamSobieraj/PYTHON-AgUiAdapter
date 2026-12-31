"""Task-state vocabulary helpers."""

from ag_ui_adapter.domain.task_states import (
    FAILURE_STATES,
    PAUSED_STATES,
    TERMINAL_STATES,
    is_failure,
    is_paused,
    is_terminal,
)


def test_vocabulary_helpers() -> None:
    assert is_paused('input-required')
    assert is_paused('auth-required')
    assert not is_paused('working')
    assert not is_paused(None)


def test_terminal_states() -> None:
    assert is_terminal('completed')
    assert is_terminal('canceled')
    assert not is_terminal('working')
    assert not is_terminal(None)


def test_failure_states() -> None:
    assert is_failure('failed')
    assert is_failure('rejected')
    assert not is_failure('completed')
    assert not is_failure(None)
    assert 'completed' not in FAILURE_STATES
    assert PAUSED_STATES and TERMINAL_STATES

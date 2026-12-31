"""A2A task-state vocabulary in the adapter's normalized (kebab-case) form."""

PAUSED_STATES = frozenset({'input-required', 'auth-required'})
TERMINAL_STATES = frozenset({'completed', 'failed', 'rejected', 'canceled'})
FAILURE_STATES = TERMINAL_STATES - {'completed'}


def is_paused(state: str | None) -> bool:
    """True when the task waits for client input (task id must be kept)."""
    return state in PAUSED_STATES


def is_terminal(state: str | None) -> bool:
    """True when the task reached a final state (task id is released)."""
    return state in TERMINAL_STATES


def is_failure(state: str | None) -> bool:
    """True when a terminal state represents a failed task."""
    return state in FAILURE_STATES

"""Sample AG-UI run payloads (validated against the same pydantic schemas)."""

from typing import Any

from ag_ui_adapter.schemas.ag_ui import RunAgentInput


def base_run_payload(**overrides: Any) -> dict[str, Any]:
    """camelCase payload in the shape the AG-UI client sends."""
    payload: dict[str, Any] = {
        'threadId': 'thread-1',
        'runId': 'run-1',
        'state': {},
        'messages': [
            {'id': 'user-1', 'role': 'user', 'content': 'Say hello'},
        ],
        'tools': [],
        'context': [],
        'forwardedProps': {},
    }
    payload.update(overrides)
    return payload


def make_run_input(**overrides: Any) -> RunAgentInput:
    """Build a schema-validated RunAgentInput from a camelCase payload."""
    return RunAgentInput.model_validate(base_run_payload(**overrides))

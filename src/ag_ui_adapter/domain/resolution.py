"""Pure target resolution: hints > forwardedProps > state > session > default."""

from dataclasses import dataclass
from typing import Any

from ag_ui_adapter.domain.errors import TargetNotResolvedError
from ag_ui_adapter.domain.keys import STATE_KEY
from ag_ui_adapter.domain.session import ThreadSession
from ag_ui_adapter.domain.target import A2ATarget, normalize_transport
from ag_ui_adapter.schemas.ag_ui import RunAgentInput


@dataclass(frozen=True, slots=True)
class TargetHints:
    """Target overrides supplied out-of-band (e.g. x-a2a-url / x-a2a-transport)."""

    url: str | None = None
    transport: str | None = None


def resolve_target(
    input_data: RunAgentInput,
    session: ThreadSession,
    hints: TargetHints,
    default_target: A2ATarget | None,
) -> tuple[A2ATarget, str, str | None]:
    """Resolve ``(target, context_id, task_id)`` for a run.

    Raises TargetNotResolvedError (mapped to HTTP 503) when no URL can be
    found in any source.
    """
    sources: list[dict[str, Any]] = []
    forwarded = (
        input_data.forwarded_props
        if isinstance(input_data.forwarded_props, dict)
        else {}
    )
    state = input_data.state if isinstance(input_data.state, dict) else {}
    if forwarded:
        sources.append(forwarded)
        nested = forwarded.get(STATE_KEY)
        if isinstance(nested, dict) and nested:
            sources.append(nested)
    if state:
        sources.append(state)
        nested = state.get(STATE_KEY)
        if isinstance(nested, dict) and nested:
            sources.append(nested)

    if hints.url or hints.transport:
        sources.insert(0, {'url': hints.url, 'transport': hints.transport})

    resolved_url: str | None = None
    resolved_transport: str | None = None
    resolved_context_id: str | None = None
    resolved_task_id: str | None = None

    for source in sources:
        resolved_url = resolved_url or source.get('url') or source.get('a2a_url')
        resolved_transport = (
            resolved_transport or source.get('transport') or source.get('a2a_transport')
        )
        resolved_context_id = (
            resolved_context_id or source.get('contextId') or source.get('context_id')
        )
        resolved_task_id = (
            resolved_task_id or source.get('taskId') or source.get('task_id')
        )

    resolved_url = (
        resolved_url
        or session.a2a_url
        or (default_target.url if default_target is not None else None)
    )
    if not resolved_url:
        raise TargetNotResolvedError()

    resolved_transport = normalize_transport(
        resolved_transport
        or session.transport
        or (default_target.transport if default_target is not None else None)
    )
    resolved_context_id = (
        resolved_context_id or session.context_id or input_data.thread_id
    )
    resolved_task_id = resolved_task_id or session.current_task_id

    return (
        A2ATarget(url=str(resolved_url), transport=resolved_transport),
        str(resolved_context_id),
        str(resolved_task_id) if resolved_task_id else None,
    )

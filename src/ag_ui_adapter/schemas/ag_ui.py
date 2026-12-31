"""AG-UI input models (request payloads, validated at the boundary)."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


def _to_camel(name: str) -> str:
    if not name:
        return name
    first, *rest = name.split('_')
    return first + ''.join(part.capitalize() for part in rest)


class AgUiModel(BaseModel):
    """Base model for AG-UI payloads (camelCase wire format, permissive)."""

    model_config = ConfigDict(
        alias_generator=_to_camel,
        populate_by_name=True,
        extra='allow',
    )


class AgUiToolCallFunction(AgUiModel):
    """The function payload of a tool call (OpenAI-style)."""

    name: str | None = None
    arguments: str | dict[str, Any] | None = None


class AgUiToolCall(AgUiModel):
    """A tool call attached to an assistant message."""

    id: str | None = None
    type: str = 'function'
    function: AgUiToolCallFunction | None = None


class AgUiTool(AgUiModel):
    """A tool definition supplied by the client (informational here)."""

    name: str | None = None
    description: str | None = None
    parameters: dict[str, Any] | None = None


class AgUiContext(AgUiModel):
    """A context item attached to the run."""

    description: str
    value: Any = None


class AgUiMessage(AgUiModel):
    """A single AG-UI message; content is protocol-specific and permissive."""

    id: str | None = None
    role: str
    content: Any = None
    name: str | None = None
    tool_calls: list[AgUiToolCall] | None = None
    tool_call_id: str | None = None
    activity_type: str | None = None
    error: str | None = None
    encrypted_value: str | None = None


class RunAgentInput(AgUiModel):
    """The AG-UI run request body."""

    thread_id: str
    run_id: str
    parent_run_id: str | None = None
    state: dict[str, Any] | None = None
    messages: list[AgUiMessage] = Field(default_factory=list, min_length=1)
    tools: list[AgUiTool] | None = None
    context: list[AgUiContext] | None = None
    forwarded_props: dict[str, Any] | None = None

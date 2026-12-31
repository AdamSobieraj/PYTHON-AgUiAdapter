"""AG-UI output event contracts (typed; wire format owned here)."""

from typing import Any

from ag_ui_adapter.schemas.ag_ui import AgUiModel

__all__ = [
    'A2AStateSnapshot',
    'A2ATaskActivity',
    'ActivitySnapshotEvent',
    'AgUiEvent',
    'ErrorEnvelope',
    'HealthStatus',
    'ReadyStatus',
    'RunErrorEvent',
    'RunFinishedEvent',
    'RunResult',
    'RunStartedEvent',
    'StateSnapshotEvent',
    'TargetInfo',
    'TextMessageContentEvent',
    'TextMessageEndEvent',
    'TextMessageStartEvent',
]


class AgUiEvent(AgUiModel):
    """Base for AG-UI stream events (each subclass fixes `type`)."""

    type: str


class RunStartedEvent(AgUiEvent):
    type: str = 'RUN_STARTED'

    thread_id: str
    run_id: str


class TextMessageStartEvent(AgUiEvent):
    type: str = 'TEXT_MESSAGE_START'

    message_id: str
    role: str = 'assistant'


class TextMessageContentEvent(AgUiEvent):
    type: str = 'TEXT_MESSAGE_CONTENT'

    message_id: str
    delta: str


class TextMessageEndEvent(AgUiEvent):
    type: str = 'TEXT_MESSAGE_END'

    message_id: str


class A2ATaskActivity(AgUiModel):
    """ACTIVITY_SNAPSHOT content describing the current A2A task."""

    task_id: str
    context_id: str
    task_state: str
    message: str | None = None
    metadata: dict[str, Any] | None = None


class ActivitySnapshotEvent(AgUiEvent):
    type: str = 'ACTIVITY_SNAPSHOT'

    message_id: str
    activity_type: str = 'A2A_TASK'
    content: dict[str, Any]
    replace: bool = True


class A2AStateSnapshot(AgUiModel):
    """Adapter-owned slice of the AG-UI state snapshot (nulls kept)."""

    initialized: bool
    url: str | None = None
    transport: str | None = None
    context_id: str | None = None
    task_id: str | None = None
    task_state: str | None = None
    last_user_message_id: str | None = None


class StateSnapshotEvent(AgUiEvent):
    type: str = 'STATE_SNAPSHOT'

    snapshot: dict[str, Any]


class TargetInfo(AgUiModel):
    url: str | None = None
    transport: str | None = None


class RunResult(AgUiModel):
    task_state: str | None = None
    context_id: str | None = None
    task_id: str | None = None
    target: TargetInfo | None = None


class RunFinishedEvent(AgUiEvent):
    type: str = 'RUN_FINISHED'

    thread_id: str
    run_id: str
    result: RunResult


class RunErrorEvent(AgUiEvent):
    type: str = 'RUN_ERROR'

    message: str
    code: str | None = None


class HealthStatus(AgUiModel):
    status: str
    service: str = 'ag-ui-a2a-adapter'
    version: str | None = None
    git_sha: str | None = None


class ReadyStatus(AgUiModel):
    status: str
    reason: str | None = None


class ErrorEnvelope(AgUiModel):
    error: str
    message: str
    request_id: str | None = None

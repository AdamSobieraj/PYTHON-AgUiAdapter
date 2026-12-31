"""A2A port: the only A2A abstraction the feature layer depends on.

Zero infrastructure imports (template: ports/) — a2a-sdk and protobuf live
exclusively in adapters/a2a, behind this boundary.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from ag_ui_adapter.domain.target import A2ATarget

__all__ = [
    'A2AArtifact',
    'A2AArtifactUpdate',
    'A2AClient',
    'A2AClientFactory',
    'A2ADirectMessage',
    'A2AOutgoingMessage',
    'A2AStatusUpdate',
    'A2AStreamEvent',
    'A2ATaskState',
]


@dataclass(frozen=True, slots=True)
class A2AArtifact:
    """Artifact payload rendered to plain text parts."""

    artifact_id: str
    parts: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class A2ATaskState:
    """A full task snapshot delivered by the agent."""

    task_id: str | None
    context_id: str | None
    state: str
    message: str | None = None
    artifacts: tuple[A2AArtifact, ...] = ()


@dataclass(frozen=True, slots=True)
class A2AStatusUpdate:
    """Incremental task-status update."""

    task_id: str | None
    context_id: str | None
    state: str
    message: str | None = None
    metadata: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class A2AArtifactUpdate:
    """Incremental artifact chunk."""

    task_id: str | None
    context_id: str | None
    artifact: A2AArtifact
    append: bool = False
    last_chunk: bool = True


@dataclass(frozen=True, slots=True)
class A2ADirectMessage:
    """A direct (non-task) message from the agent."""

    message_id: str | None
    parts: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class A2AOutgoingMessage:
    """The validated, adapter-agnostic outgoing A2A message."""

    message_id: str | None
    task_id: str | None
    context_id: str
    parts: tuple[str, ...]
    accepted_output_modes: tuple[str, ...] = ('text', 'task-status')
    metadata: dict[str, Any] = field(default_factory=dict)


type A2AStreamEvent = (
    A2ATaskState | A2AStatusUpdate | A2AArtifactUpdate | A2ADirectMessage
)


@runtime_checkable
class A2AClient(Protocol):
    """One A2A connection to an agent.

    ``send_message`` is an async-generator method: callers iterate it
    directly (``async for event in client.send_message(req)``), they do not
    await it. Implementations are ``async def … : yield …`` functions.
    """

    def send_message(
        self,
        request: A2AOutgoingMessage,
    ) -> AsyncIterator[A2AStreamEvent]: ...

    async def close(self) -> None: ...


@runtime_checkable
class A2AClientFactory(Protocol):
    """Creates A2A clients for validated targets."""

    async def create(self, target: A2ATarget) -> A2AClient: ...

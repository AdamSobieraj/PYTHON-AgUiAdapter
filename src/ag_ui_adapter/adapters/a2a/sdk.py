"""a2a-sdk adapter: the only module importing a2a-sdk and protobuf.

Everything here translates between the A2A port's domain events and the
vendor's protobuf types; vendor exceptions become the domain
TransientA2AError at this boundary (template: adapters translate vendor
exceptions into domain errors, and vendor exceptions are never leaked to
clients).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterable
from typing import Protocol

from a2a.client import ClientCallContext, ClientConfig, create_client
from a2a.client.errors import A2AClientError
from a2a.types import (
    Message,
    Part,
    Role,
    SendMessageConfiguration,
    SendMessageRequest,
    StreamResponse,
    TaskState,
)
from google.protobuf.json_format import MessageToDict

from ag_ui_adapter.domain.errors import TransientA2AError
from ag_ui_adapter.domain.target import A2ATarget, validate_target_url
from ag_ui_adapter.ports.a2a import (
    A2AArtifact,
    A2AArtifactUpdate,
    A2AClient,
    A2ADirectMessage,
    A2AOutgoingMessage,
    A2AStatusUpdate,
    A2AStreamEvent,
    A2ATaskState,
)

__all__ = ['SdkA2AClient', 'SdkA2AClientFactory', 'stream_response_to_events']


class _VendorClient(Protocol):
    """Structural view of the a2a-sdk Client (avoids importing the ABC)."""

    def send_message(
        self,
        request: SendMessageRequest,
        *,
        context: ClientCallContext | None,
    ) -> AsyncIterator[StreamResponse]: ...

    async def close(self) -> None: ...


def _normalize_task_state(value: int) -> str:
    name: str = TaskState.Name(value)
    if name.startswith('TASK_STATE_'):
        name = name[len('TASK_STATE_') :]
    return name.lower().replace('_', '-')


def _part_text(part: Part) -> str:
    if part.HasField('text') and part.text:
        return part.text
    if part.url:
        return f'[{part.media_type or "link"} attachment: {part.url}]'
    if part.raw:
        filename = f' filename={part.filename}' if part.filename else ''
        return f'[{part.media_type or "binary"} attachment{filename}]'
    if part.HasField('data'):
        return '[structured data attachment]'
    return ''


def _parts_to_texts(parts: Iterable[Part]) -> tuple[str, ...]:
    return tuple(text for text in (_part_text(part) for part in parts) if text)


def _message_text(message: Message | None) -> str:
    if message is None:
        return ''
    return '\n'.join(_parts_to_texts(message.parts))


def stream_response_to_events(response: StreamResponse) -> list[A2AStreamEvent]:
    """Map one protobuf StreamResponse onto adapter-agnostic domain events.

    All four oneof branches are checked independently (the wire allows a
    response carrying more than one payload).
    """
    events: list[A2AStreamEvent] = []

    if response.HasField('task'):
        task = response.task
        message_text = _message_text(
            task.status.message if task.status.HasField('message') else None
        )
        events.append(
            A2ATaskState(
                task_id=task.id or None,
                context_id=task.context_id or None,
                state=_normalize_task_state(task.status.state),
                message=message_text or None,
                artifacts=tuple(
                    A2AArtifact(
                        artifact_id=artifact.artifact_id,
                        parts=_parts_to_texts(artifact.parts),
                    )
                    for artifact in task.artifacts
                ),
            )
        )

    if response.HasField('message'):
        direct = response.message
        events.append(
            A2ADirectMessage(
                message_id=direct.message_id or None,
                parts=_parts_to_texts(direct.parts),
            )
        )

    if response.HasField('status_update'):
        status = response.status_update
        message_text = _message_text(
            status.status.message if status.status.HasField('message') else None
        )
        metadata = (
            MessageToDict(status.metadata)
            if status.metadata and status.metadata.fields
            else None
        )
        events.append(
            A2AStatusUpdate(
                task_id=status.task_id or None,
                context_id=status.context_id or None,
                state=_normalize_task_state(status.status.state),
                message=message_text or None,
                metadata=metadata,
            )
        )

    if response.HasField('artifact_update'):
        update = response.artifact_update
        events.append(
            A2AArtifactUpdate(
                task_id=update.task_id or None,
                context_id=update.context_id or None,
                artifact=A2AArtifact(
                    artifact_id=update.artifact.artifact_id,
                    parts=_parts_to_texts(update.artifact.parts),
                ),
                append=update.append,
                last_chunk=update.last_chunk,
            )
        )

    return events


def _build_send_request(request: A2AOutgoingMessage) -> SendMessageRequest:
    parts = [Part(text=part) for part in request.parts]
    message = Message(
        role=Role.ROLE_USER,
        message_id=request.message_id or str(uuid.uuid4()),
        context_id=request.context_id,
        task_id=request.task_id or '',
        parts=parts,
    )
    return SendMessageRequest(
        message=message,
        configuration=SendMessageConfiguration(
            accepted_output_modes=list(request.accepted_output_modes)
        ),
        metadata=dict(request.metadata),
    )


class SdkA2AClient:
    """A2AClient implementation over the a2a-sdk Client."""

    def __init__(
        self, client: _VendorClient, timeout_seconds: float | None = None
    ) -> None:
        self._client = client
        self._timeout_seconds = timeout_seconds

    async def send_message(
        self,
        request: A2AOutgoingMessage,
    ) -> AsyncIterator[A2AStreamEvent]:
        send_request = _build_send_request(request)
        context = (
            ClientCallContext(timeout=self._timeout_seconds)
            if self._timeout_seconds is not None
            else None
        )
        try:
            async for stream_response in self._client.send_message(
                send_request, context=context
            ):
                for event in stream_response_to_events(stream_response):
                    yield event
        except A2AClientError as exc:
            raise TransientA2AError() from exc

    async def close(self) -> None:
        await self._client.close()


class SdkA2AClientFactory:
    """A2AClientFactory implementation over a2a-sdk's create_client.

    Re-validates the target URL (defense in depth: the service already did
    this before streaming; here it protects against misuse of the adapter).
    """

    def __init__(
        self,
        *,
        timeout_seconds: float | None = None,
        allowed_hosts: frozenset[str] | None = None,
    ) -> None:
        self._timeout_seconds = timeout_seconds
        self._allowed_hosts = allowed_hosts

    async def create(self, target: A2ATarget) -> A2AClient:
        validate_target_url(target.url, self._allowed_hosts)
        config = ClientConfig()
        if target.transport:
            config.supported_protocol_bindings = [target.transport]
        try:
            client = await create_client(target.url, client_config=config)
        except A2AClientError as exc:
            raise TransientA2AError() from exc
        return SdkA2AClient(client, timeout_seconds=self._timeout_seconds)

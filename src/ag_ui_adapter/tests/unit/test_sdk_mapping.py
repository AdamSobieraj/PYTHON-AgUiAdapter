"""SDK adapter: protobuf StreamResponse -> domain events (no network)."""

import uuid
from collections.abc import AsyncIterator

import pytest
from a2a.client.errors import A2AClientError
from a2a.types import (
    Artifact,
    Message,
    Part,
    Role,
    SendMessageRequest,
    StreamResponse,
    Task,
    TaskArtifactUpdateEvent,
    TaskState,
    TaskStatus,
    TaskStatusUpdateEvent,
)

from ag_ui_adapter.adapters.a2a.sdk import (
    SdkA2AClient,
    SdkA2AClientFactory,
    _build_send_request,
    _part_text,
    stream_response_to_events,
)
from ag_ui_adapter.domain.errors import InvalidA2ATargetError, TransientA2AError
from ag_ui_adapter.domain.target import A2ATarget
from ag_ui_adapter.ports.a2a import (
    A2AArtifact,
    A2AArtifactUpdate,
    A2ADirectMessage,
    A2AOutgoingMessage,
    A2AStatusUpdate,
    A2ATaskState,
)


def test_status_update_event_maps() -> None:
    response = StreamResponse(
        status_update=TaskStatusUpdateEvent(
            task_id='task-1',
            context_id='ctx-1',
            status=TaskStatus(
                state=TaskState.TASK_STATE_INPUT_REQUIRED,
                message=Message(role=Role.ROLE_AGENT, parts=[Part(text='Need more.')]),
            ),
        )
    )
    [event] = stream_response_to_events(response)
    assert event == A2AStatusUpdate(
        task_id='task-1',
        context_id='ctx-1',
        state='input-required',
        message='Need more.',
    )


def test_task_event_maps_state_and_artifacts() -> None:
    response = StreamResponse(
        task=Task(
            id='task-2',
            context_id='ctx-2',
            status=TaskStatus(state=TaskState.TASK_STATE_WORKING),
            artifacts=[Artifact(artifact_id='art-1', parts=[Part(text='chunk')])],
        )
    )
    [event] = stream_response_to_events(response)
    assert event == A2ATaskState(
        task_id='task-2',
        context_id='ctx-2',
        state='working',
        artifacts=(A2AArtifact(artifact_id='art-1', parts=('chunk',)),),
    )


def test_direct_message_maps() -> None:
    response = StreamResponse(
        message=Message(message_id='m-1', role=Role.ROLE_AGENT, parts=[Part(text='Hi')])
    )
    [event] = stream_response_to_events(response)
    assert event == A2ADirectMessage(message_id='m-1', parts=('Hi',))


def test_artifact_update_maps() -> None:
    response = StreamResponse(
        artifact_update=TaskArtifactUpdateEvent(
            task_id='task-3',
            context_id='ctx-3',
            artifact=Artifact(artifact_id='art-2', parts=[Part(text='part')]),
            append=True,
            last_chunk=False,
        )
    )
    [event] = stream_response_to_events(response)
    assert event == A2AArtifactUpdate(
        task_id='task-3',
        context_id='ctx-3',
        artifact=A2AArtifact(artifact_id='art-2', parts=('part',)),
        append=True,
        last_chunk=False,
    )


def test_part_text_variants() -> None:
    assert _part_text(Part(text='plain')) == 'plain'
    assert _part_text(Part(url='http://files/x.pdf', media_type='application/pdf')) == (
        '[application/pdf attachment: http://files/x.pdf]'
    )
    assert (
        _part_text(Part(url='http://files/x.bin'))
        == '[link attachment: http://files/x.bin]'
    )
    assert (
        _part_text(Part(raw=b'xy', filename='x.bin'))
        == '[binary attachment filename=x.bin]'
    )
    data_part = Part()
    data_part.data.struct_value.update({'k': 1})
    assert _part_text(data_part) == '[structured data attachment]'


def test_unknown_response_maps_to_empty() -> None:
    assert stream_response_to_events(StreamResponse()) == []


def test_build_send_request() -> None:
    vendor_request = _build_send_request(
        A2AOutgoingMessage(
            message_id='m',
            task_id='task-1',
            context_id='ctx-1',
            parts=('one', 'two'),
            metadata={'k': 'v'},
        )
    )
    assert isinstance(vendor_request, SendMessageRequest)
    assert vendor_request.message.message_id == 'm'
    assert vendor_request.message.task_id == 'task-1'
    assert vendor_request.message.context_id == 'ctx-1'
    assert [part.text for part in vendor_request.message.parts] == ['one', 'two']
    assert dict(vendor_request.metadata) == {'k': 'v'}


def _outgoing() -> A2AOutgoingMessage:
    return A2AOutgoingMessage(
        message_id=str(uuid.uuid4()),
        task_id='t',
        context_id='c',
        parts=('hi',),
        metadata={'k': 'v'},
    )


class _ScriptedVendorClient:
    def __init__(self, events: list[StreamResponse]) -> None:
        self.events = events
        self.requests: list[SendMessageRequest] = []
        self.closed = False

    def send_message(
        self, request: SendMessageRequest, *, context: object | None = None
    ) -> AsyncIterator[StreamResponse]:
        self.requests.append(request)

        async def _stream() -> AsyncIterator[StreamResponse]:
            for event in self.events:
                yield event

        return _stream()

    async def close(self) -> None:
        self.closed = True


class _ErroringVendorClient:
    def send_message(
        self, request: SendMessageRequest, *, context: object | None = None
    ) -> AsyncIterator[StreamResponse]:
        async def _stream() -> AsyncIterator[StreamResponse]:
            raise A2AClientError('upstream 500')
            yield  # pragma: no cover (unreachable; makes this an async generator)

        return _stream()

    async def close(self) -> None:
        return None


async def test_sdk_client_streams_domain_events_and_closes() -> None:
    vendor = _ScriptedVendorClient(
        [
            StreamResponse(
                message=Message(
                    message_id='m', role=Role.ROLE_AGENT, parts=[Part(text='x')]
                )
            )
        ]
    )
    client = SdkA2AClient(vendor)
    collected: list[object] = []
    async for event in client.send_message(_outgoing()):
        collected.append(event)
    assert collected == [A2ADirectMessage(message_id='m', parts=('x',))]
    assert vendor.requests[0].message.parts[0].text == 'hi'
    await client.close()
    assert vendor.closed is True


async def test_sdk_client_translates_vendor_errors() -> None:
    client = SdkA2AClient(_ErroringVendorClient())
    with pytest.raises(TransientA2AError):
        async for _ in client.send_message(_outgoing()):
            pass


async def test_factory_rejects_disallowed_host_before_network() -> None:
    factory = SdkA2AClientFactory(allowed_hosts=frozenset({'good.example'}))
    with pytest.raises(InvalidA2ATargetError):
        await factory.create(A2ATarget(url='http://evil.example', transport='JSONRPC'))


async def test_factory_rejects_non_http_scheme_before_network() -> None:
    factory = SdkA2AClientFactory()
    with pytest.raises(InvalidA2ATargetError):
        await factory.create(A2ATarget(url='file:///etc/passwd'))

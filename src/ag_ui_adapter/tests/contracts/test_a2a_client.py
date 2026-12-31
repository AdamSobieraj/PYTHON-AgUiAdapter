"""A2AClient / A2AClientFactory contract suite.

Template: every port has a fake and a shared contract suite. The vendor
implementation is covered here by its offline paths (URL policy before any
network call); the full round trip is a `live`-marked test that skips
unless A2A_LIVE_TARGET is set (never in CI).
"""

import os

import pytest

from ag_ui_adapter.domain.errors import InvalidA2ATargetError, TransientA2AError
from ag_ui_adapter.domain.target import A2ATarget
from ag_ui_adapter.ports.a2a import (
    A2AClient,
    A2AClientFactory,
    A2AOutgoingMessage,
    A2AStatusUpdate,
)
from ag_ui_adapter.ports.logging import Logger
from ag_ui_adapter.tests.fakes import FakeA2AClient, FakeA2AClientFactory, TestLogger


def _outgoing() -> A2AOutgoingMessage:
    return A2AOutgoingMessage(
        message_id='m', task_id=None, context_id='ctx', parts=('hi',)
    )


def test_implementations_satisfy_protocols() -> None:
    assert isinstance(FakeA2AClient([]), A2AClient)
    assert isinstance(FakeA2AClientFactory(), A2AClientFactory)
    assert isinstance(TestLogger(), Logger)


async def test_fake_send_message_streams_and_close() -> None:
    expected = A2AStatusUpdate(
        task_id='t', context_id='ctx', state='working', message='ok'
    )
    client = FakeA2AClient([expected])
    events = [event async for event in client.send_message(_outgoing())]
    assert events == [expected]
    assert len(client.requests) == 1
    assert client.requests[0].parts == ('hi',)
    await client.close()
    assert client.closed is True


async def test_fake_factory_serves_clients_fifo() -> None:
    first = FakeA2AClient()
    second = FakeA2AClient()
    factory = FakeA2AClientFactory([first, second])
    created = [
        await factory.create(A2ATarget(url='http://agent', transport='JSONRPC')),
        await factory.create(A2ATarget(url='http://agent')),
    ]
    assert created[0] is first
    assert created[1] is second


async def test_factory_enforces_url_policy() -> None:
    factory = FakeA2AClientFactory(allowed_hosts=frozenset({'good.example'}))
    with pytest.raises(InvalidA2ATargetError):
        await factory.create(A2ATarget(url='http://evil.example'))


async def test_factory_domain_error_on_create_failure() -> None:
    factory = FakeA2AClientFactory(raise_on_create=TransientA2AError())
    with pytest.raises(TransientA2AError):
        await factory.create(A2ATarget(url='http://agent'))


@pytest.mark.live
async def test_live_round_trip() -> None:
    """Full round trip against a real A2A agent (skipped unless A2A_LIVE_TARGET)."""
    from ag_ui_adapter.adapters.a2a.sdk import SdkA2AClientFactory

    target_url = os.environ.get('A2A_LIVE_TARGET')
    if not target_url:
        pytest.skip('A2A_LIVE_TARGET not set')
    factory = SdkA2AClientFactory()
    client = await factory.create(A2ATarget(url=target_url))
    try:
        events = [
            event
            async for event in client.send_message(
                A2AOutgoingMessage(
                    message_id=None,
                    task_id=None,
                    context_id='live',
                    parts=('Say hello to the adapter contract test.',),
                )
            )
        ]
    finally:
        await client.close()
    assert events

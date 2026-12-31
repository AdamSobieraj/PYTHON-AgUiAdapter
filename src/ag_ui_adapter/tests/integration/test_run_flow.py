"""HTTP-level run flows: real composition with the A2A boundary faked.

Covers the migrated acceptance scenarios (T1-T4 of the original adapter)
plus error envelopes, NDJSON framing and the health endpoints.
"""

import json
from typing import Any

import httpx
from fastapi import FastAPI

from ag_ui_adapter.adapters.memory.session_store import InMemorySessionStore
from ag_ui_adapter.bootstrap import create_app, get_run_service
from ag_ui_adapter.domain.errors import TransientA2AError
from ag_ui_adapter.domain.target import A2ATarget
from ag_ui_adapter.features.run.service import RunService
from ag_ui_adapter.ports.a2a import A2AArtifact, A2AArtifactUpdate, A2AStatusUpdate
from ag_ui_adapter.tests.fakes import FakeA2AClient, FakeA2AClientFactory, TestLogger
from ag_ui_adapter.tests.fixtures import base_run_payload

DEFAULT_TARGET = A2ATarget(url='http://agent', transport='JSONRPC')


def _app(
    *,
    clients: list[FakeA2AClient] | None = None,
    allowed_hosts: frozenset[str] | None = None,
    with_target: bool = True,
    raise_on_create: Exception | None = None,
) -> tuple[FastAPI, FakeA2AClientFactory, InMemorySessionStore, TestLogger]:
    target = DEFAULT_TARGET if with_target else None
    factory = FakeA2AClientFactory(
        clients, allowed_hosts=allowed_hosts, raise_on_create=raise_on_create
    )
    store = InMemorySessionStore()
    logger = TestLogger()
    app = create_app(default_target=target)
    app.dependency_overrides[get_run_service] = lambda: RunService(
        default_target=target,
        session_store=store,
        client_factory=factory,
        logger=logger,
        allowed_hosts=allowed_hosts,
    )
    return app, factory, store, logger


async def _post(
    app: FastAPI,
    payload: dict[str, Any],
    *,
    accept: str = 'text/event-stream',
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    all_headers = dict(headers or {})
    all_headers['accept'] = accept
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url='http://testserver'
    ) as client:
        return await client.post('/', json=payload, headers=all_headers)


async def _get(app: FastAPI, path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url='http://testserver'
    ) as client:
        return await client.get(path)


def _parse_events(body: str) -> list[dict[str, Any]]:
    """Parse both SSE (`data: …`) and NDJSON frames into payloads."""
    events: list[dict[str, Any]] = []
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith('data: '):
            line = line[len('data: ') :]
        events.append(json.loads(line))
    return events


def _text_deltas(events: list[dict[str, Any]]) -> str:
    return ''.join(
        event['delta'] for event in events if event['type'] == 'TEXT_MESSAGE_CONTENT'
    )


# --- migrated acceptance scenarios -----------------------------------------


async def test_t1_completed_run_streams_text_and_finishes() -> None:
    client = FakeA2AClient(
        [
            A2AStatusUpdate(
                task_id='task-1',
                context_id='thread-1',
                state='working',
                message='Processing…',
            ),
            A2AArtifactUpdate(
                task_id='task-1',
                context_id='thread-1',
                artifact=A2AArtifact(artifact_id='art-1', parts=('Hello ',)),
                append=False,
                last_chunk=False,
            ),
            A2AArtifactUpdate(
                task_id='task-1',
                context_id='thread-1',
                artifact=A2AArtifact(artifact_id='art-1', parts=('world',)),
                append=True,
                last_chunk=True,
            ),
            A2AStatusUpdate(
                task_id='task-1',
                context_id='thread-1',
                state='completed',
                message='Done.',
            ),
        ]
    )
    app, _, _, _ = _app(clients=[client])
    response = await _post(app, base_run_payload(threadId='thread-1'))

    assert response.status_code == 200
    assert response.headers['content-type'].startswith('text/event-stream')
    events = _parse_events(response.text)
    event_types = [event['type'] for event in events]
    for expected in (
        'RUN_STARTED',
        'STATE_SNAPSHOT',
        'ACTIVITY_SNAPSHOT',
        'TEXT_MESSAGE_START',
        'TEXT_MESSAGE_CONTENT',
        'TEXT_MESSAGE_END',
    ):
        assert expected in event_types
    assert event_types[-1] == 'RUN_FINISHED'
    assert _text_deltas(events) == 'Hello world'
    final_snapshot = events[-2]['snapshot']['a2a']
    assert final_snapshot['taskId'] is None
    assert final_snapshot['taskState'] == 'completed'
    assert client.closed is True


async def test_t2_input_required_keeps_task_for_resume() -> None:
    client = FakeA2AClient(
        [
            A2AStatusUpdate(
                task_id='task-9',
                context_id='thread-9',
                state='input-required',
                message='Please provide the account number.',
            )
        ]
    )
    app, _, _, _ = _app(clients=[client])
    response = await _post(app, base_run_payload(threadId='thread-9'))

    assert response.status_code == 200
    events = _parse_events(response.text)
    final_snapshot = [event for event in events if event['type'] == 'STATE_SNAPSHOT'][
        -1
    ]['snapshot']['a2a']
    assert final_snapshot['taskId'] == 'task-9'
    assert final_snapshot['taskState'] == 'input-required'
    assert _text_deltas(events) == 'Please provide the account number.'
    assert events[-1]['type'] == 'RUN_FINISHED'
    assert events[-1]['result']['taskState'] == 'input-required'
    assert events[-1]['result']['taskId'] == 'task-9'


async def test_t3_follow_up_reuses_task_and_context() -> None:
    first = FakeA2AClient(
        [
            A2AStatusUpdate(
                task_id='task-77',
                context_id='thread-77',
                state='input-required',
                message='Need one more field.',
            )
        ]
    )
    second = FakeA2AClient(
        [
            A2AStatusUpdate(
                task_id='task-77',
                context_id='thread-77',
                state='completed',
                message='All done.',
            )
        ]
    )
    app, _, _, _ = _app(clients=[first, second])

    response1 = await _post(
        app,
        base_run_payload(
            threadId='thread-77',
            messages=[{'id': 'user-1', 'role': 'user', 'content': 'Start'}],
        ),
    )
    response2 = await _post(
        app,
        base_run_payload(
            threadId='thread-77',
            runId='run-2',
            messages=[
                {'id': 'user-1', 'role': 'user', 'content': 'Start'},
                {
                    'id': 'user-2',
                    'role': 'user',
                    'content': 'Here is the missing field',
                },
            ],
        ),
    )

    assert response1.status_code == 200
    assert response2.status_code == 200
    assert len(first.requests) == 1
    assert len(second.requests) == 1
    assert second.requests[0].task_id == 'task-77'
    assert second.requests[0].context_id == 'thread-77'
    assert second.requests[0].parts == ('Here is the missing field',)
    assert _parse_events(response2.text)[-1]['type'] == 'RUN_FINISHED'


async def test_t4_history_and_context_forwarded_once() -> None:
    client = FakeA2AClient(
        [
            A2AStatusUpdate(
                task_id='task-hist',
                context_id='thread-hist',
                state='completed',
                message='ok',
            )
        ]
    )
    app, _, _, _ = _app(clients=[client])
    payload = base_run_payload(
        threadId='thread-hist',
        messages=[
            {'id': 'sys-1', 'role': 'system', 'content': 'Use concise answers.'},
            {
                'id': 'user-1',
                'role': 'user',
                'content': 'Summarize the previous meeting.',
            },
            {'id': 'asst-1', 'role': 'assistant', 'content': 'I can do that.'},
            {'id': 'user-2', 'role': 'user', 'content': 'Also highlight action items.'},
        ],
        context=[{'description': 'Tenant', 'value': 'retail-banking'}],
    )

    response = await _post(app, payload)

    assert response.status_code == 200
    outbound = '\n'.join(client.requests[0].parts)
    assert 'Additional AG-UI context' in outbound
    assert '- Tenant: retail-banking' in outbound
    assert '[system]' in outbound
    assert '[assistant]' in outbound
    assert 'Also highlight action items.' in outbound


# --- pre-stream error envelopes ---------------------------------------------


async def test_no_target_returns_503_envelope() -> None:
    app, _, _, _ = _app(with_target=False)
    response = await _post(app, base_run_payload())
    assert response.status_code == 503
    body = response.json()
    assert body['error'] == 'no_target'
    assert body['message']
    assert body['requestId']


async def test_invalid_target_scheme_returns_400() -> None:
    app, _, _, _ = _app(with_target=False)
    response = await _post(
        app, base_run_payload(), headers={'x-a2a-url': 'file:///etc/passwd'}
    )
    assert response.status_code == 400
    assert response.json()['error'] == 'invalid_target'


async def test_disallowed_host_returns_400() -> None:
    app, _, _, _ = _app(allowed_hosts=frozenset({'good.example'}))
    response = await _post(app, base_run_payload())
    assert response.status_code == 400
    assert response.json()['error'] == 'invalid_target'


async def test_invalid_payload_returns_422() -> None:
    app, _, _, _ = _app(with_target=False)
    response = await _post(app, base_run_payload(messages=[]))
    assert response.status_code == 422
    body = response.json()
    assert body['error'] == 'invalid_request'
    assert body['message']


# --- in-stream failures ------------------------------------------------------


async def test_failed_task_yields_run_error() -> None:
    client = FakeA2AClient(
        [
            A2AStatusUpdate(
                task_id='task-4',
                context_id='thread-4',
                state='failed',
                message='The payment was rejected.',
            )
        ]
    )
    app, _, _, logger = _app(clients=[client])
    response = await _post(app, base_run_payload(threadId='thread-4'))
    assert response.status_code == 200
    events = _parse_events(response.text)
    assert events[-1] == {
        'type': 'RUN_ERROR',
        'message': 'The payment was rejected.',
        'code': 'failed',
    }
    assert ('warning', 'ag_ui_adapter_run_failed') not in logger.records
    assert client.closed is True


async def test_unavailable_agent_yields_sanitized_run_error() -> None:
    app, _, _, logger = _app(raise_on_create=TransientA2AError())
    response = await _post(app, base_run_payload(threadId='thread-5'))
    assert response.status_code == 200
    events = _parse_events(response.text)
    assert events[0]['type'] == 'RUN_STARTED'
    assert events[-1]['type'] == 'RUN_ERROR'
    assert events[-1]['code'] == 'a2a_unavailable'
    assert logger.records[-1][1] == 'ag_ui_adapter_run_failed'


# --- framing and transport ---------------------------------------------------


async def test_ndjson_framing_when_accepted() -> None:
    client = FakeA2AClient(
        [
            A2AStatusUpdate(
                task_id='t', context_id='thread-6', state='completed', message='ok'
            )
        ]
    )
    app, _, _, _ = _app(clients=[client])
    response = await _post(
        app, base_run_payload(threadId='thread-6'), accept='application/x-ndjson'
    )
    assert response.status_code == 200
    assert response.headers['content-type'].startswith('application/x-ndjson')
    assert not response.text.startswith('data: ')
    events = _parse_events(response.text)
    assert events[-1]['type'] == 'RUN_FINISHED'


async def test_star_accept_defaults_to_sse() -> None:
    client = FakeA2AClient(
        [
            A2AStatusUpdate(
                task_id='t', context_id='thread-7', state='completed', message='ok'
            )
        ]
    )
    app, _, _, _ = _app(clients=[client])
    response = await _post(app, base_run_payload(threadId='thread-7'), accept='*/*')
    assert response.headers['content-type'].startswith('text/event-stream')
    assert response.text.startswith('data: ')


# --- health, readiness, correlation ------------------------------------------


async def test_root_info_endpoint() -> None:
    app, _, _, _ = _app()
    response = await _get(app, '/')
    assert response.status_code == 200
    body = response.json()
    assert body['name'] == 'AG-UI A2A Adapter'
    assert body['postPath'] == '/'
    assert body['defaultTarget']['url'] == 'http://agent'


async def test_healthz_reports_build_identity() -> None:
    app, _, _, _ = _app()
    response = await _get(app, '/healthz')
    assert response.status_code == 200
    body = response.json()
    assert body['status'] == 'ok'
    assert body['service'] == 'ag-ui-a2a-adapter'
    assert body['gitSha'] == 'unknown'
    assert body['version']


async def test_readyz_unavailable_without_target() -> None:
    app, _, _, _ = _app(with_target=False)
    response = await _get(app, '/readyz')
    assert response.status_code == 503
    body = response.json()
    assert body['status'] == 'unavailable'
    assert body['reason']


async def test_readyz_available_with_target() -> None:
    app, _, _, _ = _app()
    response = await _get(app, '/readyz')
    assert response.status_code == 200
    assert response.json()['status'] == 'ready'


async def test_request_id_echoed_and_recorded() -> None:
    app, _, _, _ = _app(with_target=False)
    response = await _post(app, base_run_payload(), headers={'x-request-id': 'req-123'})
    assert response.headers['x-request-id'] == 'req-123'
    assert response.json()['requestId'] == 'req-123'


async def test_generated_request_id_when_absent() -> None:
    app, _, _, _ = _app(with_target=False)
    response = await _post(app, base_run_payload())
    assert len(response.headers['x-request-id']) >= 8
    assert response.json()['requestId'] == response.headers['x-request-id']

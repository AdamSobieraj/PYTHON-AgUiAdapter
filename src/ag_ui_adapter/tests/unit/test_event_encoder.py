"""Event encoder: SSE/NDJSON negotiation and None handling."""

import json

from ag_ui_adapter.schemas.events import RunErrorEvent, RunStartedEvent
from ag_ui_adapter.shared.events import EventEncoder


def test_default_accept_uses_sse() -> None:
    encoder = EventEncoder(None)
    assert encoder.media_type == 'text/event-stream'
    body = encoder.encode(RunStartedEvent(thread_id='t', run_id='r'))
    assert body.startswith('data: ')
    assert body.endswith('\n\n')
    payload = json.loads(body.removeprefix('data: '))
    assert payload['type'] == 'RUN_STARTED'
    assert payload['threadId'] == 't'
    assert payload['runId'] == 'r'


def test_star_accept_uses_sse() -> None:
    assert EventEncoder('*/*').media_type == 'text/event-stream'


def test_ndjson_when_requested() -> None:
    encoder = EventEncoder('application/x-ndjson')
    assert encoder.media_type == 'application/x-ndjson'
    body = encoder.encode(RunStartedEvent(thread_id='t', run_id='r'))
    assert body.endswith('\n')
    assert not body.startswith('data: ')
    assert json.loads(body)['type'] == 'RUN_STARTED'


def test_top_level_none_is_dropped() -> None:
    encoder = EventEncoder(None)
    body = encoder.encode(RunErrorEvent(message='boom'))
    payload = json.loads(body.removeprefix('data: '))
    assert payload == {'type': 'RUN_ERROR', 'message': 'boom'}

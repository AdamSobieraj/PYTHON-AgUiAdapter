"""Target resolution precedence: hints > forwardedProps > state > session > default."""

import pytest

from ag_ui_adapter.domain.errors import TargetNotResolvedError
from ag_ui_adapter.domain.resolution import TargetHints, resolve_target
from ag_ui_adapter.domain.session import ThreadSession
from ag_ui_adapter.domain.target import A2ATarget
from ag_ui_adapter.schemas.ag_ui import RunAgentInput


def _run(**overrides: object) -> RunAgentInput:
    payload: dict[str, object] = {
        'threadId': 'thread-1',
        'runId': 'run-1',
        'messages': [{'id': 'u', 'role': 'user', 'content': 'hi'}],
    }
    payload.update(overrides)
    return RunAgentInput.model_validate(payload)


def _session(
    a2a_url: str | None = None,
    context_id: str | None = None,
    current_task_id: str | None = None,
) -> ThreadSession:
    return ThreadSession(
        thread_id='thread-1',
        a2a_url=a2a_url,
        context_id=context_id,
        current_task_id=current_task_id,
    )


def test_default_target_used_when_nothing_else() -> None:
    target, context_id, task_id = resolve_target(
        _run(),
        _session(),
        TargetHints(),
        A2ATarget(url='http://default', transport='JSONRPC'),
    )
    assert target == A2ATarget(url='http://default', transport='JSONRPC')
    assert context_id == 'thread-1'
    assert task_id is None


def test_flat_forwarded_props_over_nested_and_default() -> None:
    run = _run(forwardedProps={'url': 'http://flat', 'a2a': {'url': 'http://nested'}})
    target, _, _ = resolve_target(
        run, _session(), TargetHints(), A2ATarget(url='http://default')
    )
    assert target.url == 'http://flat'


def test_nested_forwarded_props() -> None:
    run = _run(forwardedProps={'a2a': {'url': 'http://nested', 'transport': 'rest'}})
    target, _, _ = resolve_target(
        run, _session(), TargetHints(), A2ATarget(url='http://default')
    )
    assert target.url == 'http://nested'
    assert target.transport == 'HTTP+JSON'


def test_state_fallback() -> None:
    run = _run(state={'a2a': {'url': 'http://state'}})
    target, _, _ = resolve_target(
        run, _session(), TargetHints(), A2ATarget(url='http://default')
    )
    assert target.url == 'http://state'


def test_state_flat_over_state_nested() -> None:
    run = _run(
        state={'url': 'http://state-flat', 'a2a': {'url': 'http://state-nested'}}
    )
    target, _, _ = resolve_target(
        run, _session(), TargetHints(), A2ATarget(url='http://default')
    )
    assert target.url == 'http://state-flat'


def test_headers_win_over_forwarded_props() -> None:
    run = _run(forwardedProps={'url': 'http://flat'})
    target, _, _ = resolve_target(
        run,
        _session(),
        TargetHints(url='http://header', transport='grpc'),
        A2ATarget(url='http://default'),
    )
    assert target.url == 'http://header'
    assert target.transport == 'GRPC'


def test_transport_hint_only_still_wins() -> None:
    run = _run(forwardedProps={'url': 'http://flat', 'transport': 'grpc'})
    target, _, _ = resolve_target(
        run,
        _session(),
        TargetHints(transport='http+json'),
        A2ATarget(url='http://default'),
    )
    assert target.url == 'http://flat'
    assert target.transport == 'HTTP+JSON'


def test_session_fallback_and_task_reuse() -> None:
    session = _session(
        a2a_url='http://session', context_id='ctx-1', current_task_id='task-1'
    )
    target, context_id, task_id = resolve_target(_run(), session, TargetHints(), None)
    assert target.url == 'http://session'
    assert context_id == 'ctx-1'
    assert task_id == 'task-1'


def test_default_transport_used_when_unresolved() -> None:
    target, _, _ = resolve_target(
        _run(),
        _session(),
        TargetHints(),
        A2ATarget(url='http://d', transport='http_json'),
    )
    assert target.transport == 'HTTP+JSON'


def test_context_and_task_from_props() -> None:
    run = _run(
        forwardedProps={'url': 'http://flat', 'contextId': 'ctx-x', 'taskId': 'task-x'}
    )
    _, context_id, task_id = resolve_target(run, _session(), TargetHints(), None)
    assert context_id == 'ctx-x'
    assert task_id == 'task-x'


def test_snake_case_aliases_accepted() -> None:
    run = _run(forwardedProps={'a2a_url': 'http://flat', 'a2a_transport': 'json-rpc'})
    target, _, _ = resolve_target(run, _session(), TargetHints(), None)
    assert target.url == 'http://flat'
    assert target.transport == 'JSONRPC'


def test_no_target_raises() -> None:
    with pytest.raises(TargetNotResolvedError):
        resolve_target(_run(), _session(), TargetHints(), None)

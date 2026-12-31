"""Rendering: AG-UI messages -> A2A text parts (pure logic)."""

import pytest

from ag_ui_adapter.domain.errors import InvalidAGUiRequestError
from ag_ui_adapter.domain.rendering import (
    _content_to_text,
    _context_preamble,
    _render_message_for_context,
    _render_tool_calls,
    messages_to_parts,
    text_segments,
)
from ag_ui_adapter.domain.session import ThreadSession
from ag_ui_adapter.schemas.ag_ui import (
    AgUiContext,
    AgUiMessage,
    AgUiToolCall,
    AgUiToolCallFunction,
    RunAgentInput,
)


def test_content_to_text_string_passthrough() -> None:
    assert _content_to_text('hello') == 'hello'


def test_content_to_text_scalar_json() -> None:
    assert _content_to_text({'a': 1}) == '{"a": 1}'


def test_content_to_text_list_mixed() -> None:
    text = _content_to_text(['alpha', {'type': 'text', 'text': 'beta'}])
    assert text == 'alpha\nbeta'


def test_content_to_text_url_source() -> None:
    item = {
        'type': 'file',
        'source': {'type': 'url', 'value': 'http://x', 'mimeType': 'text/plain'},
        'filename': 'a.txt',
    }
    assert (
        _content_to_text([item]) == '[file mime=text/plain filename=a.txt url=http://x]'
    )


def test_content_to_text_data_source() -> None:
    item = {'type': 'image', 'source': {'type': 'data', 'value': 'xxx'}}
    assert _content_to_text([item]) == '[image inline-data]'


def test_content_to_text_binary_without_source() -> None:
    assert _content_to_text([{'type': 'file'}]) == '[file]'


def test_render_tool_calls_functional_and_flat() -> None:
    calls = [
        AgUiToolCall(
            id='call-1',
            function=AgUiToolCallFunction(name='search', arguments='{"q": "rag"}'),
        ),
        AgUiToolCall(id='call-2'),
    ]
    text = _render_tool_calls(calls)
    assert 'search (call-1): {"q": "rag"}' in text
    assert 'tool (call-2)' in text


def test_render_tool_call_dict_arguments_json() -> None:
    calls = [AgUiToolCall(function=AgUiToolCallFunction(name='fn', arguments={'a': 1}))]
    assert 'fn: {"a": 1}' in _render_tool_calls(calls)


def test_render_user_message() -> None:
    message = AgUiMessage(role='user', content='hi there')
    assert _render_message_for_context(message) == '[user]\nhi there'


def test_render_assistant_with_tool_calls() -> None:
    message = AgUiMessage(
        role='assistant',
        content='Let me check.',
        tool_calls=[
            AgUiToolCall(
                id='c1', function=AgUiToolCallFunction(name='lookup', arguments='{}')
            )
        ],
    )
    text = _render_message_for_context(message)
    assert text.startswith('[assistant]\n')
    assert 'Let me check.' in text
    assert 'Tool calls:' in text


def test_render_tool_result_with_error() -> None:
    message = AgUiMessage(role='tool', content='42', tool_call_id='c1', error='timeout')
    text = _render_message_for_context(message)
    assert 'Tool result for c1:\n42' in text
    assert 'Error: timeout' in text


def test_render_activity_message() -> None:
    message = AgUiMessage(role='activity', content={'k': 1}, activity_type='A2A_TASK')
    text = _render_message_for_context(message)
    assert text == '[activity]\nA2A_TASK: {"k": 1}'


def test_render_empty_message_is_empty() -> None:
    assert _render_message_for_context(AgUiMessage(role='assistant')) == ''


def test_context_preamble() -> None:
    text = _context_preamble([AgUiContext(description='Tenant', value='retail')])
    assert text == 'Additional AG-UI context:\n- Tenant: retail'


def test_context_preamble_json_value() -> None:
    text = _context_preamble([AgUiContext(description='Flags', value={'a': 1})])
    assert '- Flags: {"a": 1}' in text


def test_context_preamble_empty() -> None:
    assert _context_preamble(None) == ''
    assert _context_preamble([]) == ''


def test_text_segments() -> None:
    assert text_segments('') == []
    assert text_segments('one\ntwo\nthree') == ['one\n', 'two\n', 'three']


def _session() -> ThreadSession:
    return ThreadSession(thread_id='t')


def _run(**overrides: object) -> RunAgentInput:
    payload: dict[str, object] = {
        'threadId': 't',
        'runId': 'r',
        'messages': [
            {'id': 'a', 'role': 'system', 'content': 'be brief'},
            {'id': 'u', 'role': 'user', 'content': 'do it'},
        ],
    }
    payload.update(overrides)
    return RunAgentInput.model_validate(payload)


def test_messages_to_parts_uses_new_messages_with_transcript() -> None:
    parts, synced, last_user = messages_to_parts(_run(), _session())
    assert parts[-1] == 'do it'
    assert '[system]\nbe brief' in parts[0]
    assert 'Conversation transcript to preserve context:' in parts[0]
    assert synced == ['a', 'u']
    assert last_user == 'u'


def test_messages_to_parts_reuses_last_user_when_initialized() -> None:
    session = _session()
    session.initialized = True
    run = _run(
        messages=[
            {'id': 'a', 'role': 'assistant', 'content': 'earlier'},
            {'id': 'u', 'role': 'user', 'content': 'first'},
            {'id': 'n', 'role': 'user', 'content': 'follow up'},
        ]
    )
    session.synced_message_ids = {'a', 'u', 'n'}
    parts, synced, last_user = messages_to_parts(run, session)
    assert parts == ('follow up',)
    assert synced == ['n']
    assert last_user == 'n'


def test_messages_to_parts_state_initialized_from_payload() -> None:
    session = _session()
    run = _run(
        state={'a2a': {'initialized': True}},
        messages=[
            {'id': 'a', 'role': 'assistant', 'content': 'earlier'},
            {'id': 'u', 'role': 'user', 'content': 'again'},
        ],
    )
    session.synced_message_ids = {'a', 'u'}
    parts, _, last_user = messages_to_parts(run, session)
    assert parts == ('again',)
    assert last_user == 'u'


def test_messages_to_parts_continue_when_no_user() -> None:
    run = _run(
        messages=[
            {'id': 'a', 'role': 'assistant', 'content': 'earlier'},
            {'id': 'b', 'role': 'system', 'content': 'rules'},
        ]
    )
    parts, _, last_user = messages_to_parts(run, _session())
    assert last_user is None
    assert parts[-1] == 'Continue using the context above.'
    assert '[assistant]\nearlier' in parts[0]


def test_messages_to_parts_raises_when_empty() -> None:
    run = RunAgentInput.model_validate({'threadId': 't', 'runId': 'r'})
    with pytest.raises(InvalidAGUiRequestError):
        messages_to_parts(run, _session())


def test_messages_to_parts_raises_when_initialized_and_no_user() -> None:
    session = _session()
    session.initialized = True
    run = _run(messages=[{'id': 'a', 'role': 'assistant', 'content': 'earlier'}])
    session.synced_message_ids = {'a'}
    with pytest.raises(InvalidAGUiRequestError):
        messages_to_parts(run, session)

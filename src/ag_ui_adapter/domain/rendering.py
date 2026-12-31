"""Pure translation of AG-UI messages into A2A text parts.

No I/O and no infrastructure imports (template: domain/ is pure logic).
"""

import json
from typing import Any

from ag_ui_adapter.domain.errors import InvalidAGUiRequestError
from ag_ui_adapter.domain.keys import STATE_KEY
from ag_ui_adapter.domain.session import ThreadSession
from ag_ui_adapter.schemas.ag_ui import (
    AgUiContext,
    AgUiMessage,
    AgUiToolCall,
    RunAgentInput,
)


def text_segments(text: str) -> list[str]:
    """Split rendered text into SSE-friendly line segments."""
    if not text:
        return []
    return [segment for segment in text.splitlines(True) if segment] or [text]


def _content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return json.dumps(content, ensure_ascii=True, default=str)

    rendered: list[str] = []
    for item in content:
        if isinstance(item, str):
            rendered.append(item)
            continue
        if not isinstance(item, dict):
            rendered.append(str(item))
            continue
        item_type = str(item.get('type', '')).lower()
        if item_type == 'text':
            text = item.get('text')
            if isinstance(text, str):
                rendered.append(text)
            continue

        source = item.get('source')
        if not isinstance(source, dict):
            source = {}
        source_type = str(source.get('type', '')).lower()
        source_value = source.get('value')
        mime_type = source.get('mimeType') or source.get('mime_type')
        filename = item.get('filename')
        descriptor = item_type or 'binary'

        details: list[str] = [descriptor]
        if mime_type:
            details.append(f'mime={mime_type}')
        if filename:
            details.append(f'filename={filename}')
        if source_type == 'url' and source_value:
            details.append(f'url={source_value}')
        elif source_type == 'data':
            details.append('inline-data')
        rendered.append('[' + ' '.join(details) + ']')

    return '\n'.join(part for part in rendered if part).strip()


def _render_tool_calls(tool_calls: list[AgUiToolCall] | None) -> str:
    if not tool_calls:
        return ''

    rendered: list[str] = []
    for tool_call in tool_calls:
        function = tool_call.function
        name = (function.name if function is not None else None) or 'tool'
        arguments = function.arguments if function is not None else None
        prefix = name
        if tool_call.id:
            prefix = f'{prefix} ({tool_call.id})'
        if arguments:
            if not isinstance(arguments, str):
                arguments = json.dumps(arguments, ensure_ascii=True, default=str)
            prefix = f'{prefix}: {arguments}'
        rendered.append(prefix)
    return '\n'.join(rendered)


def _assistant_content(message: AgUiMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content.strip()
    if content is None:
        return ''
    return _content_to_text(content)


def _render_message_for_context(message: AgUiMessage) -> str:
    role = message.role.lower()

    if role == 'user':
        content = _content_to_text(message.content)
    elif role == 'assistant':
        content = _assistant_content(message)
        tool_calls = _render_tool_calls(message.tool_calls)
        if tool_calls:
            content = '\n'.join(
                part for part in (content, f'Tool calls:\n{tool_calls}') if part
            )
    elif role == 'tool':
        content = message.content.strip() if isinstance(message.content, str) else ''
        if message.tool_call_id:
            if content:
                content = f'Tool result for {message.tool_call_id}:\n{content}'
            else:
                content = f'Tool result for {message.tool_call_id}.'
        if message.error:
            if content:
                content = f'{content}\nError: {message.error}'
            else:
                content = f'Error: {message.error}'
    elif role == 'activity':
        payload = json.dumps(message.content, ensure_ascii=True, default=str)
        activity_type = message.activity_type or 'activity'
        content = f'{activity_type}: {payload}'
    else:
        content = message.content.strip() if isinstance(message.content, str) else ''

    if not content:
        return ''
    return f'[{role}]\n{content}'


def _context_preamble(context_items: list[AgUiContext] | None) -> str:
    if not context_items:
        return ''

    lines = ['Additional AG-UI context:']
    for item in context_items:
        value = item.value
        if not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=True, default=str)
        lines.append(f'- {item.description}: {value}')
    return '\n'.join(lines)


def _find_last_user(messages: list[AgUiMessage]) -> AgUiMessage | None:
    return next(
        (message for message in reversed(messages) if message.role.lower() == 'user'),
        None,
    )


def messages_to_parts(
    input_data: RunAgentInput,
    session: ThreadSession,
) -> tuple[tuple[str, ...], list[str], str | None]:
    """Translate the AG-UI run into A2A text parts.

    Returns ``(parts, synced_message_ids, last_user_message_id)``.

    Rules (preserved from the original adapter):
    - unsynced messages are always used;
    - once initialized, only the latest user message is forwarded (with a
      transcript preamble);
    - otherwise the whole history is bootstrapped for the A2A agent.
    """
    if not input_data.messages:
        raise InvalidAGUiRequestError(
            'AG-UI request must contain at least one message.'
        )

    new_messages = [
        message
        for message in input_data.messages
        if message.id not in session.synced_message_ids
    ]
    raw_state = input_data.state
    state: dict[str, Any] = raw_state if isinstance(raw_state, dict) else {}
    raw_session = state.get(STATE_KEY)
    state_session: dict[str, Any] = raw_session if isinstance(raw_session, dict) else {}

    if new_messages:
        selected_messages = new_messages
    elif session.initialized or state_session.get('initialized'):
        last_user = _find_last_user(input_data.messages)
        if last_user is None:
            raise InvalidAGUiRequestError(
                'AG-UI request does not contain a user message.'
            )
        selected_messages = [last_user]
    else:
        selected_messages = input_data.messages

    last_user = _find_last_user(selected_messages)

    preamble_chunks: list[str] = []
    context_text = _context_preamble(input_data.context)
    if context_text:
        preamble_chunks.append(context_text)

    transcript_chunks: list[str] = []
    for message in selected_messages:
        if last_user is not None and message.id == last_user.id:
            continue
        rendered = _render_message_for_context(message)
        if rendered:
            transcript_chunks.append(rendered)

    if transcript_chunks:
        preamble_chunks.append(
            'Conversation transcript to preserve context:\n\n'
            + '\n\n'.join(transcript_chunks)
        )

    parts: list[str] = []
    if preamble_chunks:
        parts.append('\n\n'.join(preamble_chunks))

    if last_user is not None:
        user_text = _content_to_text(last_user.content).strip()
        if user_text:
            parts.append(user_text)
    elif transcript_chunks:
        parts.append('Continue using the context above.')

    if not parts:
        raise InvalidAGUiRequestError(
            'No serializable AG-UI content was available for A2A.'
        )

    synced_ids = [message.id for message in selected_messages if message.id is not None]
    return tuple(parts), synced_ids, last_user.id if last_user is not None else None

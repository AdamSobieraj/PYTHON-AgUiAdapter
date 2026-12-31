"""Run service: translates one AG-UI run into A2A calls and maps the stream back.

The feature layer depends only on ports and domain (template: features never
touch infrastructure; the logger arrives through the composition root).
"""

import copy
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from ag_ui_adapter.domain.errors import AdapterError
from ag_ui_adapter.domain.keys import STATE_KEY
from ag_ui_adapter.domain.rendering import messages_to_parts, text_segments
from ag_ui_adapter.domain.resolution import TargetHints, resolve_target
from ag_ui_adapter.domain.session import ThreadSession
from ag_ui_adapter.domain.target import A2ATarget, validate_target_url
from ag_ui_adapter.domain.task_states import is_failure, is_paused, is_terminal
from ag_ui_adapter.ports.a2a import (
    A2AArtifactUpdate,
    A2AClient,
    A2AClientFactory,
    A2ADirectMessage,
    A2AOutgoingMessage,
    A2AStatusUpdate,
    A2AStreamEvent,
    A2ATaskState,
)
from ag_ui_adapter.ports.logging import Logger
from ag_ui_adapter.ports.session import SessionStore
from ag_ui_adapter.schemas.ag_ui import RunAgentInput
from ag_ui_adapter.schemas.events import (
    A2AStateSnapshot,
    A2ATaskActivity,
    ActivitySnapshotEvent,
    AgUiEvent,
    RunErrorEvent,
    RunFinishedEvent,
    RunResult,
    RunStartedEvent,
    StateSnapshotEvent,
    TargetInfo,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
)


@dataclass(frozen=True, eq=False)
class PreparedRun:
    """Everything resolved before streaming starts (immutable)."""

    input: RunAgentInput
    session: ThreadSession
    target: A2ATarget
    context_id: str
    task_id: str | None
    parts: tuple[str, ...]
    synced_ids: tuple[str, ...]
    last_user_message_id: str | None
    activity_message_id: str


class _OpenText:
    __slots__ = ('message', 'message_id')

    def __init__(self, message_id: str) -> None:
        self.message_id = message_id
        self.message = ''


def _artifact_events(
    artifact_id: str,
    parts: tuple[str, ...],
    open_messages: dict[str, _OpenText],
    *,
    append: bool,
    last_chunk: bool,
) -> list[AgUiEvent]:
    """Render artifact text into TEXT_MESSAGE_* events with per-artifact bookkeeping."""
    text = '\n'.join(part for part in parts if part)
    if not text:
        return []

    events: list[AgUiEvent] = []
    message_id = artifact_id or str(uuid.uuid4())
    segments = text_segments(text)

    if message_id not in open_messages or not append:
        previous = open_messages.get(message_id)
        if previous is not None:
            events.append(TextMessageEndEvent(message_id=previous.message_id))
            del open_messages[message_id]
        entry = _OpenText(message_id)
        open_messages[message_id] = entry
        events.append(TextMessageStartEvent(message_id=message_id))
    else:
        entry = open_messages[message_id]

    for segment in segments:
        entry.message += segment
        events.append(TextMessageContentEvent(message_id=message_id, delta=segment))

    if last_chunk:
        events.append(TextMessageEndEvent(message_id=message_id))
        open_messages.pop(message_id, None)
    return events


class RunService:
    """Owns the AG-UI -> A2A translation for a run (prepare + execute)."""

    def __init__(
        self,
        *,
        default_target: A2ATarget | None,
        session_store: SessionStore,
        client_factory: A2AClientFactory,
        logger: Logger,
        allowed_hosts: frozenset[str] | None = None,
    ) -> None:
        self._default_target = default_target
        self._session_store = session_store
        self._client_factory = client_factory
        self._logger = logger
        self._allowed_hosts = allowed_hosts

    def prepare(self, input_data: RunAgentInput, hints: TargetHints) -> PreparedRun:
        """Resolve target, messages and session state before any streaming.

        Raises domain errors (mapped to HTTP statuses by the delivery layer)
        when the run cannot start.
        """
        session = self._session_store.get_or_create(input_data.thread_id)
        target, context_id, task_id = resolve_target(
            input_data,
            session,
            hints,
            self._default_target,
        )
        validate_target_url(target.url, self._allowed_hosts)
        parts, synced_ids, last_user_message_id = messages_to_parts(input_data, session)

        session.a2a_url = target.url
        session.transport = target.transport
        session.context_id = context_id
        session.current_task_id = task_id
        if last_user_message_id is not None:
            session.last_user_message_id = last_user_message_id

        return PreparedRun(
            input=input_data,
            session=session,
            target=target,
            context_id=context_id,
            task_id=task_id,
            parts=parts,
            synced_ids=tuple(synced_ids),
            last_user_message_id=last_user_message_id,
            activity_message_id=f'a2a-task-{input_data.thread_id}',
        )

    def _state_snapshot(
        self, input_data: RunAgentInput, session: ThreadSession
    ) -> dict[str, object]:
        """Adapter-owned state slice merged into the client's state (nulls kept)."""
        raw_state = input_data.state
        base_state: dict[str, Any]
        if isinstance(raw_state, dict):
            base_state = copy.deepcopy(raw_state)
        else:
            base_state = {'clientState': raw_state}
        base_state[STATE_KEY] = A2AStateSnapshot(
            initialized=session.initialized,
            url=session.a2a_url,
            transport=session.transport,
            context_id=session.context_id,
            task_id=session.current_task_id,
            task_state=session.last_task_state,
            last_user_message_id=session.last_user_message_id,
        ).model_dump(by_alias=True)
        return base_state

    def _activity_content(
        self,
        task_id: str,
        context_id: str,
        state: str,
        message: str | None,
        metadata: dict[str, Any] | None,
    ) -> dict[str, Any]:
        return A2ATaskActivity(
            task_id=task_id,
            context_id=context_id,
            task_state=state,
            message=message,
            metadata=metadata,
        ).model_dump(by_alias=True, exclude_none=True)

    def _apply_state(
        self, session: ThreadSession, task_id: str | None, state: str
    ) -> None:
        if task_id is not None:
            session.current_task_id = task_id
        session.last_task_state = state

    def _task_state_events(
        self,
        event: A2ATaskState,
        prepared: PreparedRun,
        open_messages: dict[str, _OpenText],
    ) -> list[AgUiEvent]:
        session = prepared.session
        self._apply_state(session, event.task_id, event.state)
        events: list[AgUiEvent] = [
            ActivitySnapshotEvent(
                message_id=prepared.activity_message_id,
                content=self._activity_content(
                    session.current_task_id or '',
                    session.context_id or prepared.input.thread_id,
                    event.state,
                    event.message,
                    None,
                ),
            )
        ]
        for artifact in event.artifacts:
            events.extend(
                _artifact_events(
                    artifact.artifact_id,
                    artifact.parts,
                    open_messages,
                    append=True,
                    last_chunk=True,
                )
            )
        return events

    def _status_update_events(
        self,
        event: A2AStatusUpdate,
        prepared: PreparedRun,
    ) -> list[AgUiEvent]:
        session = prepared.session
        self._apply_state(session, event.task_id, event.state)
        if is_terminal(event.state):
            session.current_task_id = None
        return [
            ActivitySnapshotEvent(
                message_id=prepared.activity_message_id,
                content=self._activity_content(
                    session.current_task_id or '',
                    session.context_id or prepared.input.thread_id,
                    event.state,
                    event.message,
                    event.metadata,
                ),
            )
        ]

    def _artifact_update_events(
        self,
        event: A2AArtifactUpdate,
        prepared: PreparedRun,
        open_messages: dict[str, _OpenText],
    ) -> list[AgUiEvent]:
        session = prepared.session
        if event.task_id is not None:
            session.current_task_id = event.task_id
        if event.context_id is not None:
            session.context_id = event.context_id
        return _artifact_events(
            event.artifact.artifact_id,
            event.artifact.parts,
            open_messages,
            append=event.append,
            last_chunk=event.last_chunk,
        )

    def _direct_message_events(
        self,
        event: A2ADirectMessage,
        open_messages: dict[str, _OpenText],
    ) -> list[AgUiEvent]:
        text = '\n'.join(part for part in event.parts if part)
        if not text:
            return []
        message_id = event.message_id or str(uuid.uuid4())
        segments = text_segments(text)
        events: list[AgUiEvent] = [TextMessageStartEvent(message_id=message_id)]
        for segment in segments:
            events.append(TextMessageContentEvent(message_id=message_id, delta=segment))
        events.append(TextMessageEndEvent(message_id=message_id))
        open_messages.pop(message_id, None)
        return events

    def _handle_a2a_event(
        self,
        event: A2AStreamEvent,
        prepared: PreparedRun,
        open_messages: dict[str, _OpenText],
    ) -> list[AgUiEvent]:
        if isinstance(event, A2ATaskState):
            return self._task_state_events(event, prepared, open_messages)
        if isinstance(event, A2AStatusUpdate):
            return self._status_update_events(event, prepared)
        if isinstance(event, A2AArtifactUpdate):
            return self._artifact_update_events(event, prepared, open_messages)
        return self._direct_message_events(event, open_messages)

    async def execute(self, prepared: PreparedRun) -> AsyncIterator[AgUiEvent]:
        """Stream AG-UI events for a prepared run.

        In-stream failures become RUN_ERROR events with sanitized messages;
        pre-stream failures never reach this method (they are mapped to HTTP
        statuses before the response starts).
        """
        self._logger.info(
            'ag_ui_adapter_run_started',
            thread_id=prepared.input.thread_id,
            run_id=prepared.input.run_id,
            target_url=prepared.target.url,
            transport=prepared.target.transport,
        )
        open_messages: dict[str, _OpenText] = {}
        client: A2AClient | None = None
        try:
            yield RunStartedEvent(
                thread_id=prepared.input.thread_id, run_id=prepared.input.run_id
            )
            yield StateSnapshotEvent(
                snapshot=self._state_snapshot(prepared.input, prepared.session)
            )

            client = await self._client_factory.create(prepared.target)
            outgoing = A2AOutgoingMessage(
                message_id=prepared.last_user_message_id,
                task_id=prepared.task_id,
                context_id=prepared.context_id,
                parts=prepared.parts,
                metadata={
                    'ag_ui_thread_id': prepared.input.thread_id,
                    'ag_ui_run_id': prepared.input.run_id,
                    'ag_ui_parent_run_id': prepared.input.parent_run_id,
                    'ag_ui_message_count': len(prepared.parts),
                },
            )

            last_task_state: str | None = None
            last_status_text: str | None = None
            emitted_assistant_content = False

            async for a2a_event in client.send_message(outgoing):
                for ag_ui_event in self._handle_a2a_event(
                    a2a_event, prepared, open_messages
                ):
                    if isinstance(ag_ui_event, TextMessageContentEvent):
                        emitted_assistant_content = True
                    if isinstance(ag_ui_event, ActivitySnapshotEvent):
                        task_state = ag_ui_event.content.get('taskState')
                        if isinstance(task_state, str):
                            last_task_state = task_state
                        status_text = ag_ui_event.content.get('message')
                        if isinstance(status_text, str):
                            last_status_text = status_text
                    yield ag_ui_event

            for open in open_messages.values():
                yield TextMessageEndEvent(message_id=open.message_id)
            open_messages.clear()

            if last_status_text and (
                not emitted_assistant_content
                or is_paused(last_task_state)
                or is_failure(last_task_state)
            ):
                trailing_id = str(uuid.uuid4())
                yield TextMessageStartEvent(message_id=trailing_id)
                for segment in text_segments(last_status_text):
                    yield TextMessageContentEvent(message_id=trailing_id, delta=segment)
                yield TextMessageEndEvent(message_id=trailing_id)

            session = prepared.session
            session.initialized = True
            session.synced_message_ids.update(prepared.synced_ids)

            if is_paused(last_task_state):
                # Keep the current task id so follow-up runs can resume it.
                session.last_task_state = last_task_state
            elif last_task_state is not None and is_terminal(last_task_state):
                session.current_task_id = None
                session.last_task_state = last_task_state
            elif last_task_state is not None:
                session.last_task_state = last_task_state

            yield StateSnapshotEvent(
                snapshot=self._state_snapshot(prepared.input, prepared.session)
            )

            if last_task_state is not None and is_failure(last_task_state):
                yield RunErrorEvent(
                    message=last_status_text or 'The A2A task failed.',
                    code=last_task_state,
                )
                return

            yield RunFinishedEvent(
                thread_id=prepared.input.thread_id,
                run_id=prepared.input.run_id,
                result=RunResult(
                    task_state=session.last_task_state,
                    context_id=session.context_id,
                    task_id=session.current_task_id,
                    target=TargetInfo(
                        url=session.a2a_url,
                        transport=session.transport,
                    ),
                ),
            )
        except AdapterError as exc:
            self._logger.warning(
                'ag_ui_adapter_run_failed',
                thread_id=prepared.input.thread_id,
                code=exc.code,
            )
            yield RunErrorEvent(message=exc.message, code=exc.code)
        except Exception:
            self._logger.exception(
                'ag_ui_adapter_run_unhandled_error',
                thread_id=prepared.input.thread_id,
            )
            yield RunErrorEvent(message='Internal adapter error.', code='adapter_error')
        finally:
            if client is not None:
                await client.close()

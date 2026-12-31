"""Schema contracts: camelCase aliases, permissiveness, validation."""

import pytest
from pydantic import ValidationError

from ag_ui_adapter.schemas.ag_ui import AgUiMessage, RunAgentInput
from ag_ui_adapter.schemas.events import A2ATaskActivity, RunResult


def test_camel_case_aliases_roundtrip() -> None:
    model = RunAgentInput.model_validate(
        {
            'threadId': 't',
            'runId': 'r',
            'messages': [{'id': 'm', 'role': 'user', 'content': 'hi'}],
        }
    )
    assert model.thread_id == 't'
    dumped = model.model_dump(by_alias=True)
    assert dumped['threadId'] == 't'
    assert dumped['forwardedProps'] is None


def test_extra_fields_allowed() -> None:
    message = AgUiMessage.model_validate(
        {'id': 'm', 'role': 'user', 'content': 'hi', 'unknownField': 1}
    )
    assert message.model_extra is not None
    assert message.model_extra['unknownField'] == 1


def test_populate_by_name() -> None:
    model = RunAgentInput.model_validate(
        {
            'thread_id': 't',
            'run_id': 'r',
            'messages': [{'id': 'm', 'role': 'user', 'content': 'hi'}],
        }
    )
    assert model.thread_id == 't'


def test_messages_min_length_rejects_empty() -> None:
    with pytest.raises(ValidationError):
        RunAgentInput.model_validate({'threadId': 't', 'runId': 'r', 'messages': []})


def test_messages_default_allows_direct_construction() -> None:
    # The service layer handles the empty case with a domain error.
    model = RunAgentInput.model_validate({'threadId': 't', 'runId': 'r'})
    assert model.messages == []


def test_activity_payload_dumps_camel_case_and_drops_nulls() -> None:
    payload = A2ATaskActivity(
        task_id='t', context_id='c', task_state='working'
    ).model_dump(by_alias=True, exclude_none=True)
    assert payload == {'taskId': 't', 'contextId': 'c', 'taskState': 'working'}


def test_run_result_keeps_nulls_when_fully_dumped() -> None:
    payload = RunResult(task_state='completed').model_dump(by_alias=True)
    assert payload['taskState'] == 'completed'
    assert payload['taskId'] is None
    assert payload['target'] is None

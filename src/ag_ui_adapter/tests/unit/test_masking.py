"""Masking: URL credentials and secret-like keys are redacted from logs."""

from collections.abc import Callable

from ag_ui_adapter.observability.logging import StructlogLogger
from ag_ui_adapter.observability.masking import (
    mask_secret_value,
    mask_sensitive,
    mask_url_credentials,
)
from ag_ui_adapter.ports.logging import Logger


def test_url_credentials_masked() -> None:
    assert (
        mask_url_credentials('https://user:secret@host/db')
        == 'https://user:***@host/db'
    )
    assert mask_url_credentials('https://host/db') == 'https://host/db'


def test_secret_values_masked() -> None:
    assert mask_secret_value('authorization', 'Bearer x') == '***'
    assert mask_secret_value('API_KEY', 'k') == '***'
    assert mask_secret_value('thread_id', 'thread-1') == 'thread-1'
    assert mask_secret_value('token', 123) == 123


def test_processor_masks_urls_and_secrets() -> None:
    event = {
        'target_url': 'http://user:pass@api.local',
        'authorization': 'Bearer token-123',
        'token': 'abc',
        'thread_id': 'thread-1',
    }
    masked = mask_sensitive(None, 'info', event)
    assert masked['target_url'] == 'http://user:***@api.local'
    assert masked['authorization'] == '***'
    assert masked['token'] == '***'
    assert masked['thread_id'] == 'thread-1'


def test_structlog_logger_delegates() -> None:
    calls: list[tuple[str, str]] = []

    class Recorder:
        def __getattr__(self, name: str) -> Callable[..., None]:
            def _method(event: str, **_kwargs: object) -> None:
                calls.append((name, event))

            return _method

    logger = StructlogLogger(Recorder())
    logger.info('hello', thread_id='t')
    logger.exception('boom')
    assert calls == [('info', 'hello'), ('exception', 'boom')]
    assert isinstance(logger, Logger)

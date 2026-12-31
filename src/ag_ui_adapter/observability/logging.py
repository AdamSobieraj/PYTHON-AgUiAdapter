"""structlog wiring: the adapter-side implementation of the Logger port.

Only this module (and tests) may import structlog directly — features see
the Logger port (template: vendor SDKs live behind adapters/ports).
"""

import logging
import sys

import structlog
from structlog.types import Processor

from ag_ui_adapter.observability.masking import mask_sensitive
from ag_ui_adapter.ports.logging import Logger

_configured = False


class StructlogLogger:
    """Logger-port adapter over a structlog bound logger."""

    def __init__(self, inner: object) -> None:
        self._inner = inner

    def _emit(self, level: str, event: str, kwargs: dict[str, object]) -> None:
        getattr(self._inner, level)(event, **kwargs)

    def debug(self, event: str, /, **kwargs: object) -> None:
        self._emit('debug', event, kwargs)

    def info(self, event: str, /, **kwargs: object) -> None:
        self._emit('info', event, kwargs)

    def warning(self, event: str, /, **kwargs: object) -> None:
        self._emit('warning', event, kwargs)

    def error(self, event: str, /, **kwargs: object) -> None:
        self._emit('error', event, kwargs)

    def exception(self, event: str, /, **kwargs: object) -> None:
        self._emit('exception', event, kwargs)


def get_logger(name: str | None = None) -> Logger:
    """Return the Logger port backed by the configured structlog."""
    return StructlogLogger(structlog.get_logger(name))


def configure_logging(level: str = 'INFO', json_output: bool = False) -> None:
    """Configure stdlib + structlog once per process (idempotent)."""
    global _configured
    if _configured:
        return
    _configured = True

    numeric_level = getattr(logging, level.upper(), logging.INFO)
    if not isinstance(numeric_level, int):
        numeric_level = logging.INFO
    logging.basicConfig(stream=sys.stdout, level=numeric_level, format='%(message)s')

    renderer: Processor
    if json_output:
        renderer = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer()

    processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt='iso', utc=True),
        mask_sensitive,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        renderer,
    ]
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        cache_logger_on_first_use=True,
    )


def bind_request_context(request_id: str) -> None:
    """Bind the request ID into structlog contextvars for every log line."""
    structlog.contextvars.bind_contextvars(request_id=request_id)


def clear_request_context() -> None:
    """Clear bound request context (called when the request scope ends)."""
    structlog.contextvars.clear_contextvars()

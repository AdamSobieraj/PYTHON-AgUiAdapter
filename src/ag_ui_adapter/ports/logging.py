"""Logger port: structured logging without leaking structlog into features."""

from typing import Protocol, runtime_checkable


@runtime_checkable
class Logger(Protocol):
    """Minimal structured-logging surface used by the feature layer.

    Event names are stable machine-readable identifiers; keyword arguments
    carry structured context. Sensitive values are masked by the concrete
    implementation (see observability/masking).
    """

    def debug(self, event: str, /, **kwargs: object) -> None: ...

    def info(self, event: str, /, **kwargs: object) -> None: ...

    def warning(self, event: str, /, **kwargs: object) -> None: ...

    def error(self, event: str, /, **kwargs: object) -> None: ...

    def exception(self, event: str, /, **kwargs: object) -> None: ...

"""In-memory implementations of the ports (template: every port has a fake)."""

from collections.abc import AsyncIterator

from ag_ui_adapter.domain.target import A2ATarget, validate_target_url
from ag_ui_adapter.ports.a2a import (
    A2AClient,
    A2AOutgoingMessage,
    A2AStreamEvent,
)


class TestLogger:
    """Logger-port test double recording every call."""

    __test__ = False  # not a pytest test class; don't collect

    def __init__(self) -> None:
        self.records: list[tuple[str, str]] = []

    def _record(self, level: str, event: str, **_kwargs: object) -> None:
        self.records.append((level, event))

    def debug(self, event: str, /, **kwargs: object) -> None:
        self._record('debug', event, **kwargs)

    def info(self, event: str, /, **kwargs: object) -> None:
        self._record('info', event, **kwargs)

    def warning(self, event: str, /, **kwargs: object) -> None:
        self._record('warning', event, **kwargs)

    def error(self, event: str, /, **kwargs: object) -> None:
        self._record('error', event, **kwargs)

    def exception(self, event: str, /, **kwargs: object) -> None:
        self._record('exception', event, **kwargs)


class FakeA2AClient:
    """Scripted A2AClient: yields fixed domain events, records the request."""

    def __init__(self, events: list[A2AStreamEvent] | None = None) -> None:
        self._events = events or []
        self.requests: list[A2AOutgoingMessage] = []
        self.closed = False

    async def send_message(
        self,
        request: A2AOutgoingMessage,
    ) -> AsyncIterator[A2AStreamEvent]:
        self.requests.append(request)
        for event in self._events:
            yield event

    async def close(self) -> None:
        self.closed = True


class FakeA2AClientFactory:
    """A2AClientFactory serving scripted clients in FIFO order.

    Enforces the same URL policy as the real factory (SSRF guard), so the
    contract suite exercises the port's behavior, not just the plumbing.
    """

    def __init__(
        self,
        clients: list[FakeA2AClient] | None = None,
        *,
        allowed_hosts: frozenset[str] | None = None,
        raise_on_create: Exception | None = None,
    ) -> None:
        self._clients = list(clients or [])
        self._allowed_hosts = allowed_hosts
        self._raise_on_create = raise_on_create
        self.targets: list[A2ATarget] = []

    async def create(self, target: A2ATarget) -> A2AClient:
        validate_target_url(target.url, self._allowed_hosts)
        self.targets.append(target)
        if self._raise_on_create is not None:
            raise self._raise_on_create
        if self._clients:
            return self._clients.pop(0)
        return FakeA2AClient()

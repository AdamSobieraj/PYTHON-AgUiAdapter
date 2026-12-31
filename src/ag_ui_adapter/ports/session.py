"""Session port: per-thread state across runs (template: ports/)."""

from typing import Protocol, runtime_checkable

from ag_ui_adapter.domain.session import ThreadSession


@runtime_checkable
class SessionStore(Protocol):
    """Stores thread sessions for the adapter's lifetime."""

    def get(self, thread_id: str) -> ThreadSession | None: ...

    def get_or_create(self, thread_id: str) -> ThreadSession: ...

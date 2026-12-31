"""Per-thread session state carried across AG-UI runs (domain object)."""

from dataclasses import dataclass, field


@dataclass(slots=True)
class ThreadSession:
    """Adapter-owned state for one AG-UI thread.

    The adapter reuses the client's thread id as the session id, so
    follow-up runs can resume the A2A context/task without the client
    resending it.
    """

    thread_id: str
    a2a_url: str | None = None
    transport: str | None = None
    context_id: str | None = None
    current_task_id: str | None = None
    last_task_state: str | None = None
    last_user_message_id: str | None = None
    initialized: bool = False
    synced_message_ids: set[str] = field(default_factory=set)

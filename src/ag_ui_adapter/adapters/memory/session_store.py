"""In-memory session store (the adapter for the SessionStore port)."""

from ag_ui_adapter.domain.session import ThreadSession


class InMemorySessionStore:
    """Dict-backed thread sessions for a single-process adapter."""

    def __init__(self) -> None:
        self._sessions: dict[str, ThreadSession] = {}

    def get(self, thread_id: str) -> ThreadSession | None:
        return self._sessions.get(thread_id)

    def get_or_create(self, thread_id: str) -> ThreadSession:
        session = self._sessions.get(thread_id)
        if session is None:
            session = ThreadSession(thread_id=thread_id)
            self._sessions[thread_id] = session
        return session

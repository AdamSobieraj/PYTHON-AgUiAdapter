"""SSE / NDJSON rendering of AG-UI events (transport negotiated on Accept)."""

import json

from ag_ui_adapter.schemas.events import AgUiEvent

SSE_MEDIA_TYPE = 'text/event-stream'
NDJSON_MEDIA_TYPE = 'application/x-ndjson'


class EventEncoder:
    """Renders typed AG-UI events into the negotiated transport framing.

    Top-level nulls are dropped from the payload (legacy wire behavior);
    nulls nested inside objects (e.g. state snapshots) are preserved.
    """

    def __init__(self, accept: str | None = None) -> None:
        accept_value = (accept or '').lower()
        self._use_sse = (
            not accept_value
            or 'text/event-stream' in accept_value
            or '*/*' in accept_value
        )

    @property
    def media_type(self) -> str:
        return SSE_MEDIA_TYPE if self._use_sse else NDJSON_MEDIA_TYPE

    def encode(self, event: AgUiEvent) -> str:
        payload = {
            key: value
            for key, value in event.model_dump(by_alias=True).items()
            if value is not None
        }
        body = json.dumps(payload, ensure_ascii=True, separators=(',', ':'))
        if self._use_sse:
            return f'data: {body}\n\n'
        return f'{body}\n'

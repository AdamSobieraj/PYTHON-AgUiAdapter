"""AG-UI run endpoint (thin router: validate -> service -> stream).

Template: routers parse/validate, call one service function, and map the
result — no business logic here.
"""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from ag_ui_adapter.bootstrap import get_run_service
from ag_ui_adapter.domain.resolution import TargetHints
from ag_ui_adapter.features.run.keys import X_A2A_TRANSPORT_HEADER, X_A2A_URL_HEADER
from ag_ui_adapter.features.run.service import RunService
from ag_ui_adapter.schemas.ag_ui import RunAgentInput
from ag_ui_adapter.schemas.events import ErrorEnvelope
from ag_ui_adapter.shared.events import EventEncoder

router = APIRouter(tags=['ag-ui'])


@router.post(
    '/',
    responses={
        400: {
            'model': ErrorEnvelope,
            'description': 'A2A target is invalid or not allowed.',
        },
        422: {
            'model': ErrorEnvelope,
            'description': 'AG-UI payload failed validation.',
        },
        503: {'model': ErrorEnvelope, 'description': 'No A2A target is configured.'},
    },
)
async def run_agentic_chat(
    request: Request,
    input_data: RunAgentInput,
    service: Annotated[RunService, Depends(get_run_service)],
) -> StreamingResponse:
    """Translate one AG-UI run into A2A calls and stream AG-UI events back.

    The content type follows the Accept header: ``text/event-stream``
    (default) or ``application/x-ndjson``.
    """
    encoder = EventEncoder(request.headers.get('accept'))
    hints = TargetHints(
        url=request.headers.get(X_A2A_URL_HEADER),
        transport=request.headers.get(X_A2A_TRANSPORT_HEADER),
    )
    prepared = service.prepare(input_data, hints)

    async def event_generator() -> AsyncGenerator[str, None]:
        async for event in service.execute(prepared):
            yield encoder.encode(event)

    return StreamingResponse(event_generator(), media_type=encoder.media_type)

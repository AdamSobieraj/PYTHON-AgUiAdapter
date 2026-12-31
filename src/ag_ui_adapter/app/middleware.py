"""Request correlation: request ID bound to logs and the response header.

Template: request IDs propagate through logs and error reports.
"""

import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from ag_ui_adapter.features.run.keys import X_REQUEST_ID_HEADER
from ag_ui_adapter.observability.logging import (
    bind_request_context,
    clear_request_context,
)

request_id_var: ContextVar[str | None] = ContextVar('request_id', default=None)


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Assigns (or echoes) a request ID for every request."""

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get(X_REQUEST_ID_HEADER) or str(uuid.uuid4())
        token = request_id_var.set(request_id)
        bind_request_context(request_id)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
            clear_request_context()
        response.headers[X_REQUEST_ID_HEADER] = request_id
        return response

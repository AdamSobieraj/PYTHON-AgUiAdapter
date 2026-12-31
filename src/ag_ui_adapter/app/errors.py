"""Domain errors -> HTTP mapping (template: exception handlers in app/)."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ag_ui_adapter.app.middleware import request_id_var
from ag_ui_adapter.domain.errors import AdapterError
from ag_ui_adapter.observability.logging import get_logger

logger = get_logger(__name__)


def _envelope(error: str, message: str) -> dict[str, Any]:
    request_id = request_id_var.get()
    return {'error': error, 'message': message, 'requestId': request_id}


def register_error_handlers(app: FastAPI) -> None:
    """Map domain errors and framework errors onto the error envelope."""

    @app.exception_handler(AdapterError)
    async def adapter_error_handler(
        request: Request, exc: AdapterError
    ) -> JSONResponse:
        logger.warning(
            'ag_ui_adapter_request_rejected', code=exc.code, path=request.url.path
        )
        return JSONResponse(
            _envelope(exc.code, exc.message), status_code=exc.status_code
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        logger.warning('ag_ui_adapter_invalid_payload', path=request.url.path)
        return JSONResponse(
            _envelope('invalid_request', 'The AG-UI run payload is invalid.'),
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception('ag_ui_adapter_unhandled_error', path=request.url.path)
        return JSONResponse(
            _envelope('internal_error', 'Internal adapter error.'),
            status_code=500,
        )

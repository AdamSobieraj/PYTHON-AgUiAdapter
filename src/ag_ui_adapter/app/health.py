"""Liveness/readiness and service info endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from ag_ui_adapter.bootstrap import get_default_target
from ag_ui_adapter.config import Settings, get_settings
from ag_ui_adapter.domain.keys import STATE_KEY
from ag_ui_adapter.domain.target import DEFAULT_A2A_AGENT_URL, A2ATarget
from ag_ui_adapter.schemas.events import HealthStatus, ReadyStatus
from ag_ui_adapter.shared.version import SERVICE_NAME, app_version

router = APIRouter(tags=['health'])


@router.get('/', include_in_schema=False)
async def root(
    default_target: Annotated[A2ATarget | None, Depends(get_default_target)],
) -> JSONResponse:
    """Adapter info (kept out of the OpenAPI schema)."""
    return JSONResponse(
        {
            'name': 'AG-UI A2A Adapter',
            'postPath': '/',
            'healthz': '/healthz',
            'readyz': '/readyz',
            'defaultTarget': {
                'url': default_target.url if default_target else None,
                'transport': default_target.transport if default_target else None,
            },
            'forwardedProps': {
                STATE_KEY: {
                    'url': DEFAULT_A2A_AGENT_URL,
                    'transport': 'JSONRPC',
                }
            },
        }
    )


@router.get('/healthz')
async def healthz(
    settings: Annotated[Settings, Depends(get_settings)],
) -> HealthStatus:
    """Liveness: process is up and reports its build identity."""
    return HealthStatus(
        status='ok',
        service=SERVICE_NAME,
        version=app_version(),
        git_sha=settings.git_sha,
    )


@router.get('/readyz')
async def readyz(
    default_target: Annotated[A2ATarget | None, Depends(get_default_target)],
) -> JSONResponse:
    """Readiness: a default A2A target must be configured."""
    if default_target is None:
        payload = ReadyStatus(
            status='unavailable',
            reason='No default A2A target configured (A2A_AGENT_URL).',
        ).model_dump(by_alias=True, exclude_none=True)
        return JSONResponse(payload, status_code=503)
    return JSONResponse(ReadyStatus(status='ready').model_dump(by_alias=True))

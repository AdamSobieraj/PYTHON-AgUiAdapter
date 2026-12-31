"""App factory: middleware, error handlers, routers (no business logic)."""

from fastapi import FastAPI

from ag_ui_adapter.app.errors import register_error_handlers
from ag_ui_adapter.app.health import router as health_router
from ag_ui_adapter.app.middleware import RequestIdMiddleware
from ag_ui_adapter.features.run.router import router as run_router
from ag_ui_adapter.shared.version import app_version


def build_app() -> FastAPI:
    """Assemble the FastAPI application."""
    app = FastAPI(
        title='AG-UI A2A Adapter',
        description='Independent adapter fronting A2A agents with an AG-UI endpoint.',
        version=app_version(),
    )
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(run_router)
    return app

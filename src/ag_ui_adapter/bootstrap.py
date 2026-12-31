"""Composition root (template: the only place concrete implementations are chosen).

Order matters: the Depends providers below are defined before the
application import, so the router layer can bind them without an import
cycle (bootstrap -> app -> router -> bootstrap).
"""

from typing import Annotated

from fastapi import Depends, FastAPI

from ag_ui_adapter.adapters.a2a.sdk import SdkA2AClientFactory
from ag_ui_adapter.adapters.memory.session_store import InMemorySessionStore
from ag_ui_adapter.config import Settings, get_settings
from ag_ui_adapter.domain.target import A2ATarget, normalize_transport
from ag_ui_adapter.features.run.service import RunService
from ag_ui_adapter.observability.logging import configure_logging, get_logger
from ag_ui_adapter.ports.a2a import A2AClientFactory
from ag_ui_adapter.ports.session import SessionStore

_session_store: InMemorySessionStore | None = None
_client_factory: SdkA2AClientFactory | None = None


def _allowed_hosts(settings: Settings) -> frozenset[str] | None:
    if not settings.a2a_allowed_hosts:
        return None
    return frozenset(host.lower() for host in settings.a2a_allowed_hosts)


def get_default_target(
    settings: Annotated[Settings, Depends(get_settings)],
) -> A2ATarget | None:
    """Default A2A target from configuration, or None when unset."""
    if not settings.a2a_agent_url:
        return None
    return A2ATarget(
        url=settings.a2a_agent_url,
        transport=normalize_transport(settings.a2a_agent_transport),
    )


def get_session_store(
    settings: Annotated[Settings, Depends(get_settings)],
) -> SessionStore:
    """Shared in-memory session store (single-process adapter)."""
    global _session_store
    if _session_store is None:
        _session_store = InMemorySessionStore()
    return _session_store


def get_client_factory(
    settings: Annotated[Settings, Depends(get_settings)],
) -> A2AClientFactory:
    """a2a-sdk client factory with the SSRF allow-list and timeout applied."""
    global _client_factory
    if _client_factory is None:
        _client_factory = SdkA2AClientFactory(
            timeout_seconds=settings.a2a_timeout_seconds,
            allowed_hosts=_allowed_hosts(settings),
        )
    return _client_factory


def get_run_service(
    default_target: Annotated[A2ATarget | None, Depends(get_default_target)],
    session_store: Annotated[SessionStore, Depends(get_session_store)],
    client_factory: Annotated[A2AClientFactory, Depends(get_client_factory)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RunService:
    """RunService bound to the configured adapters and logger."""
    return RunService(
        default_target=default_target,
        session_store=session_store,
        client_factory=client_factory,
        logger=get_logger('ag_ui_adapter.features.run'),
        allowed_hosts=_allowed_hosts(settings),
    )


# The application import must stay after the providers so routers can bind them.
from ag_ui_adapter.app.application import build_app  # noqa: E402  (justified: import order)


def create_app(*, default_target: A2ATarget | None = None) -> FastAPI:
    """Build the FastAPI application (entry point for the CLI and tests)."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    app = build_app()
    if default_target is not None:
        app.dependency_overrides[get_default_target] = lambda: default_target
    return app


def reset_singletons() -> None:
    """Test hook: discard process singletons and the settings cache."""
    global _session_store, _client_factory
    _session_store = None
    _client_factory = None
    get_settings.cache_clear()

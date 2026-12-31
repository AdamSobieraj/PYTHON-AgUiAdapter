"""CLI entry point (template: main.py is a thin uvicorn launcher)."""

import click
import uvicorn

from ag_ui_adapter.bootstrap import create_app
from ag_ui_adapter.config import Settings
from ag_ui_adapter.domain.target import (
    DEFAULT_A2A_AGENT_URL,
    A2ATarget,
    normalize_transport,
)

TRANSPORT_CHOICES = ('jsonrpc', 'http+json', 'grpc')


@click.command(context_settings={'help_option_names': ['-h', '--help']})
@click.option(
    '--host', default=None, help='Bind host (default: ADAPTER_HOST, then 127.0.0.1).'
)
@click.option(
    '--port',
    type=int,
    default=None,
    help='Bind port (default: ADAPTER_PORT, then 10100).',
)
@click.option(
    '--a2a-url',
    'a2a_url',
    default=None,
    help='Default A2A agent URL (default: A2A_AGENT_URL, then 127.0.0.1:10004).',
)
@click.option(
    '--a2a-transport',
    'a2a_transport',
    type=click.Choice(TRANSPORT_CHOICES),
    default=None,
    help='A2A transport binding for the default target.',
)
def main(
    host: str | None,
    port: int | None,
    a2a_url: str | None,
    a2a_transport: str | None,
) -> None:
    """Run the AG-UI to A2A adapter with uvicorn."""
    settings = Settings()
    effective_host = host or settings.adapter_host
    effective_port = port if port is not None else settings.adapter_port
    target = A2ATarget(
        url=a2a_url or settings.a2a_agent_url or DEFAULT_A2A_AGENT_URL,
        transport=normalize_transport(a2a_transport or settings.a2a_agent_transport),
    )
    app = create_app(default_target=target)
    uvicorn.run(app, host=effective_host, port=effective_port, log_config=None)

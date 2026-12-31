"""A2A target model, transport normalization, and the SSRF guard."""

from dataclasses import dataclass
from urllib.parse import urlsplit

from ag_ui_adapter.domain.errors import InvalidA2ATargetError

DEFAULT_A2A_AGENT_URL = 'http://127.0.0.1:10004'
ALLOWED_SCHEMES = ('http', 'https')


@dataclass(frozen=True, slots=True)
class A2ATarget:
    """A concrete A2A endpoint to call (validated URL + optional binding)."""

    url: str
    transport: str | None = None


def normalize_transport(value: str | None) -> str | None:
    """Map user-friendly transport names onto the a2a-sdk binding names."""
    if not value:
        return None
    normalized = value.strip().lower()
    if normalized in {'jsonrpc', 'json-rpc'}:
        return 'JSONRPC'
    if normalized in {'http+json', 'rest', 'http_json'}:
        return 'HTTP+JSON'
    if normalized == 'grpc':
        return 'GRPC'
    return value.strip()


def validate_target_url(
    url: str,
    allowed_hosts: frozenset[str] | None = None,
) -> None:
    """Enforce the scheme and host policy before any outbound fetch.

    Template rule: user-provided URLs are validated (allow-list of schemes
    and hosts) before the service fetches them — this is the SSRF guard.
    """
    try:
        parsed = urlsplit(url.strip())
    except ValueError as exc:
        raise InvalidA2ATargetError('The A2A target URL is malformed.') from exc
    if parsed.scheme not in ALLOWED_SCHEMES:
        raise InvalidA2ATargetError('The A2A target URL must use http or https.')
    host = parsed.hostname
    if not host:
        raise InvalidA2ATargetError('The A2A target URL is missing a host.')
    if allowed_hosts is not None and host.lower() not in allowed_hosts:
        raise InvalidA2ATargetError(
            'The A2A target host is not allowed by this adapter.'
        )

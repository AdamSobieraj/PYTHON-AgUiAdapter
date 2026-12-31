"""Domain error types.

Services raise these; the delivery layer (app/errors.py) maps them onto
HTTP status codes and the standard error envelope (template: domain errors
are raised by services, adapters translate vendor exceptions into them at
the boundary).
"""

from typing import ClassVar


class AdapterError(Exception):
    """Base class for adapter domain errors carrying their own HTTP mapping."""

    status_code: ClassVar[int] = 500
    code: ClassVar[str] = 'adapter_error'
    default_message: ClassVar[str] = 'Adapter error.'

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class TargetNotResolvedError(AdapterError):
    """No A2A target could be resolved from any configuration source."""

    status_code = 503
    code = 'no_target'
    default_message = (
        'No A2A target URL was configured. Provide A2A_AGENT_URL or x-a2a-url.'
    )


class InvalidA2ATargetError(AdapterError):
    """The A2A target URL violates the adapter's scheme/host policy (SSRF guard)."""

    status_code = 400
    code = 'invalid_target'
    default_message = 'The A2A target URL is not allowed by this adapter.'


class InvalidAGUiRequestError(AdapterError):
    """The AG-UI run payload could not be translated into an A2A message."""

    status_code = 422
    code = 'invalid_request'
    default_message = 'The AG-UI run payload is invalid.'


class TransientA2AError(AdapterError):
    """The A2A agent was unreachable or failed; safe to surface to callers."""

    status_code = 502
    code = 'a2a_unavailable'
    default_message = 'The A2A agent is unreachable or returned an error.'

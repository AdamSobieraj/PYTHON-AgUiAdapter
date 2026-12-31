"""Sensitive-data masking (template: PII/credentials masked before logs).

Pure logic; applied as a structlog processor so it can be unit-tested
without a logging backend.
"""

import re
from collections.abc import Mapping, MutableMapping
from typing import Any

_URL_CREDENTIALS = re.compile(r'(://[^:/@\s]+):([^@\s]+)@')
SECRET_KEYS = frozenset(
    {
        'authorization',
        'api_key',
        'apikey',
        'token',
        'password',
        'secret',
        'x_api_key',
    }
)


def mask_url_credentials(value: str) -> str:
    """Turn ``scheme://user:pass@host`` into ``scheme://user:***@host``."""
    return _URL_CREDENTIALS.sub(r'\1:***@', value)


def mask_secret_value(key: str, value: Any) -> Any:
    """Mask values whose key looks secret-like."""
    if isinstance(value, str) and key.lower().replace('-', '_') in SECRET_KEYS:
        return '***'
    return value


def mask_sensitive(
    _logger: object,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> Mapping[str, Any]:
    """structlog processor: mask secret-like keys and URL credentials."""
    for key, value in event_dict.items():
        if not isinstance(value, str):
            continue
        if key.lower().replace('-', '_') in SECRET_KEYS:
            event_dict[key] = '***'
        else:
            event_dict[key] = mask_url_credentials(value)
    return event_dict

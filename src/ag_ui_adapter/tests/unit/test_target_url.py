"""SSRF guard: scheme and host allow-list, plus transport normalization."""

import pytest

from ag_ui_adapter.domain.errors import InvalidA2ATargetError
from ag_ui_adapter.domain.target import normalize_transport, validate_target_url


def test_valid_url() -> None:
    validate_target_url('http://agent.local:10004/a2a')
    validate_target_url(
        'https://agent.example.com/path', frozenset({'agent.example.com'})
    )


def test_scheme_restricted() -> None:
    with pytest.raises(InvalidA2ATargetError):
        validate_target_url('file:///etc/passwd')
    with pytest.raises(InvalidA2ATargetError):
        validate_target_url('gopher://host')


def test_host_allow_list() -> None:
    with pytest.raises(InvalidA2ATargetError):
        validate_target_url('http://evil.example', frozenset({'good.example'}))
    validate_target_url('http://Good.Example:8080/x', frozenset({'good.example'}))


def test_missing_host() -> None:
    with pytest.raises(InvalidA2ATargetError):
        validate_target_url('http://')


@pytest.mark.parametrize(
    ('raw', 'expected'),
    [
        ('jsonrpc', 'JSONRPC'),
        ('JSON-RPC', 'JSONRPC'),
        ('http+json', 'HTTP+JSON'),
        ('rest', 'HTTP+JSON'),
        ('grpc', 'GRPC'),
        ('custom', 'custom'),
        (None, None),
        ('', None),
    ],
)
def test_normalize_transport(raw: str | None, expected: str | None) -> None:
    assert normalize_transport(raw) == expected

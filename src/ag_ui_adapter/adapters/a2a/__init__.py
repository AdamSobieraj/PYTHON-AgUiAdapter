"""a2a-sdk adapter (the only package importing a2a-sdk and protobuf)."""

from ag_ui_adapter.adapters.a2a.sdk import (
    SdkA2AClient,
    SdkA2AClientFactory,
    stream_response_to_events,
)

__all__ = ['SdkA2AClient', 'SdkA2AClientFactory', 'stream_response_to_events']

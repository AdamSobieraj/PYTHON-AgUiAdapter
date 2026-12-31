"""Build identity (template: /healthz reports version + git SHA)."""

import importlib.metadata as metadata

SERVICE_NAME = 'ag-ui-a2a-adapter'
PACKAGE_NAME = 'PYTHON-AgUiAdapter'


def app_version() -> str:
    """Package version, falling back to a local marker when not installed."""
    try:
        return metadata.version(PACKAGE_NAME)
    except metadata.PackageNotFoundError:
        return '0.0.0+local'

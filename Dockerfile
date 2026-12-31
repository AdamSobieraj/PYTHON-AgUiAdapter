# PYTHON-AgUiAdapter — standalone AG-UI → A2A adapter service
#
# Multi-stage (CLAUDE.md): uv builder (frozen, byte-compiled) → runtime.
# Both stages share the same base image — ghcr.io/astral-sh/uv:python3.12-bookworm-slim
# (consistent with the PYTHON-RagIngestion family) — so the /opt/venv
# interpreter symlink copied from build is guaranteed portable into runtime.
# The project is installed *non-editable*, so the hatch-built wheel is what ships
# into site-packages — and hatch excludes tests, so the image contains no test
# code and no `src/` tree. (uv ships in the base image but is not used at runtime.)
# The runtime stage also hardens the base image for Trivy: it refreshes the Debian
# packages (clears the fixed HIGH/CRITICAL CVEs) and removes pip (dead weight that
# carries its own CVE plus a vulnerable vendored setuptools).

# ── Stage 1: build ────────────────────────────────────────────────────────────
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build
WORKDIR /app

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1

# Layer 1: lockfile → resolved dependencies (cached until pyproject/uv.lock change).
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/home/app/.cache/uv,uid=1000,gid=1000 \
    uv venv /opt/venv --python 3.12 && \
    uv sync --frozen --no-dev --no-editable --python /opt/venv/bin/python

# Layer 2: source → build the project wheel (tests excluded) and install non-editable.
COPY src ./src
RUN --mount=type=cache,target=/home/app/.cache/uv,uid=1000,gid=1000 \
    uv sync --frozen --no-dev --no-editable --python /opt/venv/bin/python

# ── Stage 2: runtime ──────────────────────────────────────────────────────────
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS runtime
LABEL org.opencontainers.image.description="Standalone AG-UI to A2A adapter"

# Refresh base OS packages to the latest bookworm-security revisions. This clears
# the fixed HIGH/CRITICAL CVEs Trivy reports for the base image (openssl, zlib,
# zstd, perl, gnutls, util-linux, shadow-utils). Runs as root, before USER app.
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# The base `uv` image ships pip, which (a) carries its own CVE and (b) vendors a
# copy of setuptools inside `pip/_vendor/` — that vendored copy is the "setuptools"
# finding Trivy's image scan reports. This service installs its deps with `uv`
# (build stage) and runs `python -m ag_ui_adapter` (no pip at runtime), so pip is
# dead weight. Removing pip clears both pip's own CVE and the vendored setuptools.
# Runs as root, before USER app.
RUN sp=$(python -c 'import site; print(site.getsitepackages()[0])') \
    && rm -rf "$sp/pip" \
    && find "$sp" -maxdepth 1 -name 'pip-*.dist-info' -exec rm -rf {} + \
    && rm -f /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.12

# Homelab CA bundle (A2A agent / LLM on a private CA) — required for TLS trust.
COPY root-ca.pem /usr/local/share/ca-certificates/localca.crt
RUN update-ca-certificates

# Non-root user with fixed UID/GID 1000. -m creates the home directory
# (useradd without -m only records it in /etc/passwd, so the chown below would
# fail with "cannot access '/home/app'").
RUN groupadd -g 1000 app && \
    useradd -m -u 1000 -g 1000 -s /bin/sh -d /home/app app && \
    chown app:app /home/app

# Non-editable install already placed the code in site-packages (tests excluded).
COPY --from=build --chown=app:app /opt/venv /opt/venv

# Build provenance: git SHA + app version, reported by /healthz (see shared/version.py).
ARG GIT_SHA=unknown
ENV GIT_SHA=${GIT_SHA} \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    CERTINFO=/etc/ssl/certs/ca-certificates.crt \
    AWS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt

WORKDIR /home/app
USER app

EXPOSE 10100
# Forwards AG-UI runs to an A2A agent (A2A_AGENT_URL / A2A_AGENT_TRANSPORT).
CMD ["python", "-m", "ag_ui_adapter"]

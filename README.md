# PYTHON-AgUiAdapter

Standalone **AG-UI → A2A adapter** (FastAPI). It translates
**AG-UI** protocol requests (`RunAgentInput`, `AgUiMessage`, …) into **A2A**
calls against an A2A agent (e.g. the `PYTHON-AgentA2A` service) and returns the
result as AG-UI (an **SSE** or **NDJSON** stream — selected by the `Accept`
header).

The service is **self-contained**: it does not import code from any other
platform service. It talks to the A2A agent over the network only.

---

## Architecture

Structured per the `CLAUDE.md` template (ports & adapters / hexagonal):

```
  AG-UI client                     ┌─────────────────────────────────────────┐
  (RunAgentInput, events)  ───────▶│  app/        delivery layer (thin)      │
  (SSE / NDJSON)          ◀──────── │   · router         · middleware (request-id)
                                    │   · errors→HTTP      · /healthz /readyz    │
                                    │  features/run/  (service = AG-UI↔A2A bridge)
                                    │  ports/        (A2AClient, SessionStore, Logger)
                                    │  adapters/     (a2a/sdk.py, memory/session_store.py)
                                    └───────────────┬─────────────────────────┘
                                                    ▼  A2A (JSON-RPC / HTTP+JSON / gRPC)
                                       A2A agent  (PYTHON-AgentA2A)
```

- `domain/` — pure business logic: A2A target + **SSRF guard** (`target.py`),
  task-state normalization (`task_states.py`), A2A → AG-UI event mapping
  (`rendering.py`), session (`session.py`), domain errors (`errors.py`), keys
  (`keys.py`).
- `schemas/` — pydantic contracts: AG-UI DTOs (`ag_ui.py`), AG-UI events
  (`events.py`), health status.
- `ports/` — interfaces (`typing.Protocol`): `A2AClient` / `A2AClientFactory`,
  `SessionStore`, `Logger`. Zero infrastructure imports.
- `adapters/` — implementations: `a2a/sdk.py` (a2a-sdk), `memory/session_store.py`.
- `features/run/` — vertical slice: `router.py` (thin) + `service.py`
  (bridge) + `keys.py`.
- `observability/` — logging (structlog) + `masking.py` (masks PII/secrets
  before they reach the log — pure logic, a structlog processor).
- `app/` — delivery layer: app factory, request-id middleware, domain-error →
  HTTP mapping, `/healthz` + `/readyz`.
- `bootstrap.py` — the **only** composition point (DI via `Depends`).
- `config.py` — the **only** reader of `os.environ` (pydantic-BaseSettings).

## Requirements

- Python **≥ 3.12**
- [`uv`](https://docs.astral.sh/uv/)
- A running A2A agent (address in `A2A_AGENT_URL`)

## Setup

```bash
cp .env.example .env      # set A2A_AGENT_URL (the A2A agent address)
uv sync --extra dev
```

## Quality (gate)

A single quality gate — `CLAUDE.md`: *"a task is done when the gate is
green"*:

```bash
make check     # format-check → lint → type-check → tests → coverage → smoke
make test      # tests only (unit + contracts + integration)
make format    # ruff format + lint autofix
```

Manually:

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy .
uv run pytest
uv run coverage report --fail-under=90 \
  --include="src/ag_ui_adapter/domain/*,src/ag_ui_adapter/schemas/*,src/ag_ui_adapter/observability/*,src/ag_ui_adapter/config.py"
```

The gate enforces **90% coverage** on `domain/`, `schemas/`, `observability/`
and config validation (`config.py`).

## Running (local)

```bash
python -m ag_ui_adapter \
  --host 127.0.0.1 \
  --port 10100 \
  --a2a-url http://127.0.0.1:10004 \
  --a2a-transport jsonrpc
```

| Endpoint | Purpose |
|----------|---------|
| `POST /` | Run AG-UI (forwards to A2A; SSE or NDJSON per `Accept`) |
| `GET /` | Adapter info (outside OpenAPI) |
| `GET /healthz` | Liveness: version + git SHA |
| `GET /readyz` | Readiness: `503` when no A2A target is set |

## Docker

**Multi-stage** image (`uv builder` → runtime), **non-root**
(UID/GID 1000), no test code (hatch excludes `tests/`) and no `src/` tree in
the runtime stage. Both stages share the same base image
(`ghcr.io/astral-sh/uv:python3.12-bookworm-slim`, consistent with
PYTHON-RagIngestion). The homelab CA bundle (`root-ca.pem`) is enabled in the
runtime stage; `GIT_SHA` as an `ARG`.

> Note: the image build was not run here (no Docker daemon in this
> environment). The entry point (`python -m ag_ui_adapter`) and the
> non-editable install (code in `site-packages`, without `tests/`) were
> verified locally.

```bash
docker build --build-arg GIT_SHA="$(git rev-parse HEAD)" -t python-aguiadapter .
docker run --rm -it -p 10100:10100 --env-file .env python-aguiadapter
```

## Configuration

Full list with comments: [`.env.example`](.env.example).

| Variable | Default | Description |
|----------|---------|-------------|
| `A2A_AGENT_URL` | `http://127.0.0.1:10004`* | A2A agent address |
| `A2A_AGENT_TRANSPORT` | — | `jsonrpc` \| `http+json` \| `grpc` |
| `A2A_ALLOWED_HOSTS` | — | host allow-list (SSRF guard), CSV |
| `A2A_TIMEOUT_SECONDS` | — | call timeout (1..3600) |
| `ADAPTER_HOST` | `127.0.0.1` | server host |
| `ADAPTER_PORT` | `10100` | server port |
| `LOG_LEVEL` | `INFO` | log level |
| `LOG_JSON` | `false` | JSON-formatted logs |
| `GIT_SHA` | `unknown` | build version (`ARG GIT_SHA` in CI) |

\* effective default target in `domain/target.py`; `/readyz` returns `503`
when the target is not set.

---

## Compliance with the `CLAUDE.md` template

The service is a **stateless streaming bridge** (no database, queue, cache,
object storage, or user accounts) — some template rules are **not applicable**
here and were intentionally skipped.

**Applied:**
- Ports & adapters; `bootstrap.py` as the only composition point (DI via `Depends`).
- `config.py` as the sole reader of `os.environ` (pydantic-BaseSettings); no secrets in the repo.
- Clean domain errors raised in the service, mapped to HTTP in `app/` (consistent error envelope).
- SSRF guard: user-supplied URLs validated (scheme `http/https` + optional host allow-list) before the fetch.
- Structured logging (structlog) + PII/secret masking in `observability/masking.py` (pure logic, a processor).
- Request-id (correlation middleware) + `/healthz` (version + git SHA) + `/readyz`.
- Gate: `ruff` (format+lint) + `mypy --strict` + `pytest`; **90% coverage** on `domain/`, `schemas/`, `observability/` and config.
- Docker image: non-root, no test code, CA bundle, `GIT_SHA`.
- CI: gitleaks + pip-audit + Trivy + Semgrep; release: SBOM (syft) + signature (cosign) + GHCR.

**Skipped (not applicable to a stateless adapter):**
- Database (Postgres / SQLAlchemy / Alembic) — the adapter keeps no state; the
  session is a lightweight in-memory object (`ports/session.py` backed by
  `InMemorySessionStore`).
- Redis / queues / object storage — no heavy async work beyond streaming.
- OAuth2/OIDC authentication — homelab, no user accounts.
- i18n (gettext) — the client interface is the AG-UI contract; the service
  emits no copy of its own (beyond the fixed error envelope).
- Profiled JSON config (`config_loader.py` + `config/*.json`) — the service
  reads env; a profiled config would be surplus here.
- Testcontainers / Docker test tier — no real-database dependencies; tests run
  against fakes and boundary mocks (httpx).
- Feature flags — no features to toggle.

---

## License

MIT-licensed. See the [LICENSE](LICENSE) file (Copyright (c) 2026 DocPC).

---

## Provenance

Extracted from the donor project `PYTHON-Agent-MCP` (package `buissnes_agent`,
subpackage `ag_ui_adapter`) — the code was duplicated, with no shared wheel.
Imports remapped `buissnes_agent.ag_ui_adapter.*` → `ag_ui_adapter.*`.

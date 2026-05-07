# MCP integration — implementation plan

> **Audience:** the engineer (or future Claude session) implementing MCP
> support alongside the existing A2A integration. Treat this doc as the
> source of truth for *what* to build and *why* — file paths, dependency
> pins, exact ADK API signatures, test matrix, and migration steps are
> spelled out so you can pick this up and execute without rediscovery.
>
> **Status:** plan only — nothing in this doc has been built yet.
> **Targets:** `google-adk==1.31.1`, `a2a-sdk==0.3.26`, `mcp` (Python SDK)
> ≥ 1.10, MCP authorization spec (OAuth 2.1 + RFC 8707) as of 2026-04.

---

## 1. Background — why MCP, why separately

### 1.1 A2A vs MCP at a glance

| | **A2A** (already implemented) | **MCP** (this plan) |
|---|---|---|
| Connects | Agent ↔ Agent | Agent ↔ Tools / Resources / Prompts |
| Mental model | "Delegate this task to a peer agent" | "Call this function / read this resource" |
| Discovery doc | `/.well-known/agent-card.json` | `/.well-known/oauth-protected-resource` (RFC 9728) |
| Transport | JSON-RPC (HTTP / gRPC) | JSON-RPC over **Streamable HTTP** (recommended) or stdio |
| Statefulness | Task-oriented (Tasks, Artifacts) | Session-oriented (initialize → tools/list → tools/call) |
| Auth (this repo today) | Custom signed-JWT bearer (private_key_jwt) | **OAuth 2.1 + Resource Indicators** (per spec) |
| ADK 1.31 client | `RemoteA2aAgent` | `McpToolset` |
| ADK 1.31 server | `to_a2a()` returns Starlette app | No first-class helper — use the upstream `mcp` SDK's `FastMCP` / `mcp.server` and mount on Starlette |

### 1.2 When you'd use MCP instead of (or alongside) A2A

* **MCP** — when you want the orchestrator's LLM to call discrete *tools*
  (functions) or read *resources* with deterministic schemas, the way it
  calls native ADK function tools today. Think: "give the agent a calendar
  API," "give the agent a code search," "give the agent a database
  read-only port." MCP servers are typically thin shims over an existing
  service.
* **A2A** — when the *callee* is itself an autonomous agent that may plan,
  call its own tools, and return reasoned output (not just a function
  result).
* In practice the orchestrator we built can carry **both** at once:
  `LlmAgent(..., tools=[McpToolset(...)], sub_agents=[RemoteA2aAgent(...)])`.

### 1.3 Goal of this plan

Add a new sibling project `mcp_skill_server/` that exposes the same
domain as the A2A skill provider (knowledge skills) over MCP, and wire
the existing `a2a_orchestrator/` to consume it via `McpToolset`. End
state:

```
                   ┌── A2A (signed JWT)         ──► a2a_skill_provider (ADK + to_a2a)
orchestrator ─────►│
                   └── MCP (OAuth 2.1 / dev JWT) ──► mcp_skill_server   (FastMCP)
```

---

## 2. MCP authorization spec — what we MUST implement

Source: [Authorization — Model Context Protocol](https://modelcontextprotocol.io/specification/draft/basic/authorization) and the [June 2025 spec update](https://auth0.com/blog/mcp-specs-update-all-about-auth/).

### 2.1 Roles

| Role | Who | Notes |
|---|---|---|
| **Resource Server (RS)** | the MCP server | Validates tokens; **does not** issue them. |
| **Authorization Server (AS)** | external IdP (Auth0, Google, Keycloak, …) or, for dev, our own minimal AS | Issues access tokens via OAuth 2.1 flows. |
| **Client** | the orchestrator | Discovers AS, obtains token, attaches as bearer. |

### 2.2 Required server endpoints

* `POST /mcp` (or whatever path you choose) — the MCP JSON-RPC endpoint.
* `GET /.well-known/oauth-protected-resource` (RFC 9728) — returns:

  ```json
  {
    "resource": "https://mcp.example.com/mcp",
    "authorization_servers": ["https://auth.example.com"],
    "scopes_supported": ["mcp.read", "knowledge.summarize", "knowledge.qa"],
    "bearer_methods_supported": ["header"]
  }
  ```

* On any unauthenticated request, return `401` with:

  ```
  WWW-Authenticate: Bearer resource_metadata="https://mcp.example.com/.well-known/oauth-protected-resource"
  ```

### 2.3 Required client behaviour

1. Hit MCP endpoint without a token → expect `401` + `WWW-Authenticate`.
2. Fetch the resource metadata → discover `authorization_servers[*]`.
3. Fetch each AS's `/.well-known/oauth-authorization-server` (RFC 8414) for
   `token_endpoint`, `jwks_uri`, `registration_endpoint`, supported flows.
4. (Optional) Dynamic client registration via RFC 7591, or use a
   pre-registered `client_id`/`client_secret`.
5. Run an OAuth 2.1 flow:
   * **Service-to-service** → `client_credentials`.
   * **User-delegated** → `authorization_code` + **PKCE**.
6. Token request **MUST include `resource=<mcp-server-url>`** (RFC 8707).
   This binds the token's audience to our MCP server so a malicious
   server can't replay it elsewhere.
7. Send `Authorization: Bearer <access_token>` on every MCP call.

### 2.4 Required server-side validation

* Cryptographic verification (JWKS from AS, or RFC 7662 introspection if
  opaque).
* Strict `aud` check — must equal the MCP server's resource URL exactly.
* `iss` matches one of the trusted `authorization_servers`.
* `exp` not past, `nbf`/`iat` sane, `scope` covers the requested call.
* (Optional, recommended) replay cache on `jti` for short-lived tokens.

---

## 3. Project layout

Add as a sibling to the existing two projects:

```
agent2agent/
├── a2a_skill_provider/                   # existing
├── a2a_orchestrator/                     # existing — minor additions
├── mcp_skill_server/                     # NEW
│   ├── pyproject.toml
│   ├── README.md
│   ├── Dockerfile
│   ├── .env.example
│   ├── scripts/
│   │   └── generate_keys.sh              # symlink/copy of the A2A one
│   ├── src/mcp_skill/
│   │   ├── __init__.py
│   │   ├── __main__.py                   # uvicorn entrypoint
│   │   ├── settings.py
│   │   ├── logging_config.py
│   │   ├── server.py                     # FastMCP + Starlette mount
│   │   ├── tools.py                      # @mcp.tool definitions
│   │   ├── resources.py                  # @mcp.resource definitions (optional)
│   │   └── auth/
│   │       ├── __init__.py
│   │       ├── verifier.py               # OAuth/JWT verifier
│   │       ├── middleware.py             # 401 + WWW-Authenticate
│   │       ├── metadata.py               # /.well-known/oauth-protected-resource
│   │       ├── jwks_client.py            # caches the AS's JWKS
│   │       └── trust_store.py            # dev-mode static keys (parallels A2A)
│   └── tests/
│       ├── conftest.py
│       ├── test_metadata.py
│       ├── test_verifier.py
│       └── test_middleware.py
└── docs/
    └── mcp_integration_plan.md           # this file
```

We deliberately do **not** put this inside `a2a_skill_provider/`; A2A and
MCP are independent contracts and should ship independently.

---

## 4. Dependencies

### 4.1 `mcp_skill_server/pyproject.toml`

```toml
[project]
name = "mcp-skill-server"
version = "0.1.0"
description = "Production MCP skill server compatible with Google ADK 1.31."
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "google-adk==1.31.1",          # for shared tool semantics if we reuse
    "mcp>=1.10",                   # MCP Python SDK (FastMCP lives here)
    "starlette>=0.41",
    "uvicorn[standard]>=0.34",
    "httpx>=0.28",
    "PyJWT[crypto]>=2.9",
    "cryptography>=43",
    "pydantic>=2.10",
    "pydantic-settings>=2.5",
    "python-dotenv>=1.0",
    "structlog>=24.4",
    "cachetools>=5.5",             # JWKS TTL cache
]

[project.optional-dependencies]
dev = [
    "pytest>=8.3",
    "pytest-asyncio>=0.24",
    "respx>=0.21",                 # mock the AS
]

[project.scripts]
mcp-skill-server = "mcp_skill.__main__:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/mcp_skill"]
```

### 4.2 Orchestrator additions

Add to `a2a_orchestrator/pyproject.toml`:

```toml
# already-present `google-adk==1.31.1` brings the McpToolset; nothing new
# at the package level. We *do* need the upstream mcp SDK explicitly:
# (already a transitive dep of google-adk, but pin it here to be safe)
"mcp>=1.10",
```

---

## 5. Detailed implementation

### 5.1 Configuration — `src/mcp_skill/settings.py`

Same shape as `skill_provider.settings.Settings` but with MCP-specific
fields:

```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MCP_SKILL_", env_file=".env")

    host: str = "0.0.0.0"
    port: int = 9443
    public_base_url: str = "https://mcp.example.com"
    mcp_path: str = "/mcp"           # MCP JSON-RPC endpoint
    log_level: str = "INFO"

    # --- Auth mode ------------------------------------------------------
    # "oauth"  : production - validate tokens issued by an external AS
    # "dev_jwt": local dev   - same private_key_jwt model as the A2A side
    auth_mode: Literal["oauth", "dev_jwt"] = "oauth"

    # --- Common across both modes --------------------------------------
    # The 'aud' value the token MUST carry (RFC 8707 resource indicator).
    # By spec this MUST equal the canonical MCP endpoint URL.
    auth_resource: str = "https://mcp.example.com/mcp"
    auth_required_scopes: list[str] = []   # union of all scopes any tool needs
    auth_clock_skew_seconds: int = 30
    auth_replay_cache_ttl_seconds: int = 600

    # --- oauth mode ----------------------------------------------------
    auth_authorization_servers: list[str] = []     # issuer URLs (https://...)
    auth_jwks_cache_ttl_seconds: int = 3600

    # --- dev_jwt mode (parallels skill_provider) -----------------------
    auth_issuers_dir: Path = Path("./trusted_issuers")
    auth_max_token_lifetime_seconds: int = 600

    # --- TLS / mTLS (same as skill_provider) ---------------------------
    tls_cert_file: Path | None = None
    tls_key_file: Path | None = None
    tls_client_ca_file: Path | None = None
```

### 5.2 Tools — `src/mcp_skill/tools.py`

Use FastMCP's decorator API. Mirror the A2A skills so the orchestrator
gets the same capability over either channel:

```python
from mcp.server.fastmcp import FastMCP
import re

mcp = FastMCP(
    name="knowledge-mcp",
    instructions="Knowledge tools for the orchestrator.",
)

@mcp.tool()
def summarize_text(text: str, max_sentences: int = 3) -> dict:
    """Extract the most important sentences from a passage."""
    if not text or not text.strip():
        return {"summary": "", "sentence_count": 0}
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    chosen = sentences[: max(1, max_sentences)]
    return {"summary": " ".join(chosen), "sentence_count": len(chosen)}

@mcp.tool()
def answer_question(question: str, context: str | None = None) -> dict:
    """Answer a question, optionally grounded in supplied context."""
    return {
        "question": question.strip(),
        "context_provided": bool(context and context.strip()),
        # In production replace with a real LLM/RAG call.
    }

# Optional: expose a resource (read-only data source).
@mcp.resource("knowledge://about")
def about() -> str:
    return "Knowledge MCP server v0.1 — exposes summarize_text + answer_question."
```

### 5.3 Auth — `src/mcp_skill/auth/`

#### `auth/verifier.py` — token verification

Two strategies behind a single interface:

```python
from typing import Protocol
from dataclasses import dataclass

@dataclass(frozen=True)
class AuthenticatedClient:
    issuer: str
    subject: str
    scopes: frozenset[str]
    jti: str | None
    expires_at: int

class TokenVerifier(Protocol):
    def verify(self, token: str) -> AuthenticatedClient: ...

class TokenVerificationError(Exception):
    pass
```

Concrete implementations:

* **`OAuthJwtVerifier`** — for `auth_mode="oauth"`:
  * Maintains a `JwksClient` per trusted AS (TTL-cached, refreshes on
    unknown `kid`).
  * On `verify(token)`:
    1. Decode header → look up `kid` in the JWKS for the issuer named in
       the *unverified* `iss` claim (which must be in
       `auth_authorization_servers`).
    2. `jwt.decode(..., audience=settings.auth_resource, issuer=iss,
       algorithms=ALLOWED)`.
    3. Optionally call `introspection_endpoint` (RFC 7662) instead, for
       opaque tokens — gated by an env flag.
    4. Verify required scopes are present.
    5. Record `jti` in `ReplayCache` (reuse the one from
       `skill_provider/auth/verifier.py` verbatim — copy or factor into a
       shared `auth_common` package; see §10).

* **`DevJwtVerifier`** — for `auth_mode="dev_jwt"`:
  * **Identical** to `skill_provider.auth.verifier.JwtVerifier`. Lift it
    into a shared module so both projects import the same code.

#### `auth/jwks_client.py` — JWKS fetching with TTL cache

```python
import httpx
from cachetools import TTLCache
import jwt

class JwksClient:
    def __init__(self, issuer: str, jwks_uri: str, ttl_seconds: int = 3600):
        self._jwks_uri = jwks_uri
        self._issuer = issuer
        self._cache: TTLCache[str, dict] = TTLCache(maxsize=1, ttl=ttl_seconds)
        self._http = httpx.Client(timeout=5.0)

    def get_signing_key(self, kid: str):
        try:
            jwks = self._cache["jwks"]
        except KeyError:
            jwks = self._http.get(self._jwks_uri).raise_for_status().json()
            self._cache["jwks"] = jwks
        for jwk in jwks["keys"]:
            if jwk.get("kid") == kid:
                return jwt.PyJWK(jwk).key
        # Refresh once on miss in case of recent key rotation.
        del self._cache["jwks"]
        return self.get_signing_key(kid) if kid not in (None, "") else None
```

#### `auth/metadata.py` — RFC 9728 endpoint

```python
from starlette.responses import JSONResponse

def protected_resource_metadata(settings) -> JSONResponse:
    return JSONResponse({
        "resource": settings.auth_resource,
        "authorization_servers": settings.auth_authorization_servers,
        "scopes_supported": settings.auth_required_scopes,
        "bearer_methods_supported": ["header"],
        # Optional but recommended:
        "resource_documentation": f"{settings.public_base_url}/docs",
    })
```

#### `auth/middleware.py` — Starlette middleware

```python
class McpAuthMiddleware(BaseHTTPMiddleware):
    PUBLIC_PATHS = frozenset({
        "/healthz",
        "/.well-known/oauth-protected-resource",
    })

    def __init__(self, app, verifier, *, resource_metadata_url: str):
        super().__init__(app)
        self._verifier = verifier
        self._meta_url = resource_metadata_url

    async def dispatch(self, request, call_next):
        if request.url.path in self.PUBLIC_PATHS:
            return await call_next(request)
        token = self._bearer(request)
        if not token:
            return self._challenge("missing bearer token")
        try:
            client = self._verifier.verify(token)
        except TokenVerificationError as e:
            return self._challenge(str(e))
        request.state.mcp_client = client
        return await call_next(request)

    def _challenge(self, detail: str) -> Response:
        return JSONResponse(
            {"error": "unauthorized", "detail": detail},
            status_code=401,
            headers={
                "WWW-Authenticate":
                    f'Bearer resource_metadata="{self._meta_url}", '
                    f'error="invalid_token"'
            },
        )
```

The `WWW-Authenticate` header is the **critical** piece that lets MCP
clients (including ADK's `McpToolset` once it implements RFC 9728
discovery) auto-discover where to authenticate.

### 5.4 Server wiring — `src/mcp_skill/server.py`

```python
from starlette.applications import Starlette
from starlette.routing import Mount, Route
from starlette.responses import JSONResponse
from .tools import mcp
from .auth.middleware import McpAuthMiddleware
from .auth.metadata import protected_resource_metadata
from .auth.verifier import OAuthJwtVerifier, DevJwtVerifier
from .settings import Settings

def build_app(settings: Settings) -> Starlette:
    if settings.auth_mode == "oauth":
        verifier = OAuthJwtVerifier.from_settings(settings)
    else:
        verifier = DevJwtVerifier.from_settings(settings)

    # FastMCP exposes a Streamable-HTTP ASGI app via `mcp.streamable_http_app()`
    # in mcp>=1.10. (For older releases use `mcp.sse_app()`.)
    mcp_app = mcp.streamable_http_app()

    routes = [
        Route("/healthz",
              lambda r: JSONResponse({"status": "ok"})),
        Route("/.well-known/oauth-protected-resource",
              lambda r: protected_resource_metadata(settings)),
        Mount(settings.mcp_path, app=mcp_app),
    ]
    app = Starlette(routes=routes)
    app.add_middleware(
        McpAuthMiddleware,
        verifier=verifier,
        resource_metadata_url=
            f"{settings.public_base_url}/.well-known/oauth-protected-resource",
    )
    app.state.settings = settings
    return app
```

### 5.5 Entrypoint — `src/mcp_skill/__main__.py`

Identical pattern to `skill_provider/__main__.py`: read settings,
configure logging, optionally enable TLS/mTLS, run uvicorn.

### 5.6 Orchestrator-side wiring

#### Add MCP settings to `a2a_orchestrator/src/orchestrator/settings.py`

```python
# --- MCP -----------------------------------------------------------
mcp_enabled: bool = False
mcp_url: str = "https://mcp.example.com/mcp"

# Production: client_credentials against an external AS.
mcp_oauth_token_url: str | None = None
mcp_oauth_client_id: str | None = None
mcp_oauth_client_secret: str | None = Field(default=None, repr=False)
mcp_oauth_scopes: list[str] = []

# Dev parity with A2A: reuse the same private key + dev_jwt mode.
mcp_dev_jwt: bool = False
```

#### Build the toolset — `a2a_orchestrator/src/orchestrator/mcp_client.py` (new)

```python
from typing import Optional
import httpx
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import (
    StreamableHTTPConnectionParams,
)
from google.adk.auth.auth_credential import (
    AuthCredential, AuthCredentialTypes, OAuth2Auth,
)
from fastapi.openapi.models import (
    OAuth2, OAuthFlows, OAuthFlowClientCredentials,
)

from .auth import JwtSigner, load_private_key
from .settings import Settings

def build_mcp_toolset(settings: Settings) -> Optional[McpToolset]:
    if not settings.mcp_enabled:
        return None

    if settings.mcp_dev_jwt:
        # Dev parity with A2A: mint a JWT per request via header_provider.
        signer = JwtSigner(
            private_key=load_private_key(settings.private_key_file,
                                         settings.private_key_passphrase),
            algorithm=settings.jwt_algorithm,
            issuer=settings.client_id,
            subject=settings.client_id,
            audience=settings.mcp_url,                  # RFC 8707
            lifetime_seconds=settings.jwt_lifetime_seconds,
            scopes=settings.jwt_scopes,
        )
        def header_provider(_ctx) -> dict[str, str]:
            return {"Authorization": f"Bearer {signer.mint()}"}
        return McpToolset(
            connection_params=StreamableHTTPConnectionParams(
                url=settings.mcp_url, timeout=30,
            ),
            header_provider=header_provider,
        )

    # Production: ADK's OAuth2 client_credentials exchange.
    scheme = OAuth2(flows=OAuthFlows(clientCredentials=OAuthFlowClientCredentials(
        tokenUrl=settings.mcp_oauth_token_url,
        scopes={s: s for s in settings.mcp_oauth_scopes},
    )))
    credential = AuthCredential(
        auth_type=AuthCredentialTypes.OAUTH2,
        oauth2=OAuth2Auth(
            client_id=settings.mcp_oauth_client_id,
            client_secret=settings.mcp_oauth_client_secret,
            audience=settings.mcp_url,                  # RFC 8707 resource
            token_endpoint_auth_method="client_secret_basic",
        ),
    )
    return McpToolset(
        connection_params=StreamableHTTPConnectionParams(
            url=settings.mcp_url, timeout=30,
        ),
        auth_scheme=scheme,
        auth_credential=credential,
    )
```

> **Note:** As of ADK 1.31.1, `McpToolset` supports the `client_credentials`
> grant via `OAuth2CredentialExchanger` ([PR #2061](https://github.com/google/adk-python/pull/2061)).
> Discovery via RFC 9728 (`oauth-protected-resource`) is **not yet** baked
> into ADK; for now we configure the token URL explicitly. If/when ADK
> ships full RFC 9728 discovery, drop `mcp_oauth_token_url` and let the
> toolset learn it from the server's `WWW-Authenticate` header.

#### Wire it into `agent.build_agent`

```python
def build_agent(settings: Settings) -> tuple[LlmAgent, httpx.AsyncClient]:
    httpx_client = build_httpx_client(settings)
    sub_agents = [build_remote_skill_provider(settings, httpx_client)]
    tools: list = []
    mcp = build_mcp_toolset(settings)
    if mcp is not None:
        tools.append(mcp)
    return (
        LlmAgent(
            model=settings.model,
            name="orchestrator",
            description="Workflow orchestrator (A2A peers + MCP tools).",
            instruction=ORCHESTRATOR_INSTRUCTION,
            sub_agents=sub_agents,
            tools=tools,
        ),
        httpx_client,
    )
```

Update `ORCHESTRATOR_INSTRUCTION` to mention the MCP tools as a routing
target alongside the existing A2A peer.

---

## 6. Test plan

### 6.1 `mcp_skill_server/tests/`

| Test | Asserts |
|---|---|
| `test_metadata.py::test_well_known_resource_doc` | RFC 9728 doc has `resource`, `authorization_servers`, correct `bearer_methods_supported`. |
| `test_metadata.py::test_health_is_public` | `GET /healthz` 200. |
| `test_middleware.py::test_unauth_returns_www_authenticate` | 401 + header `Bearer resource_metadata=...`. |
| `test_middleware.py::test_valid_token_passes` | Crafted JWT → request reaches the FastMCP mount. |
| `test_middleware.py::test_audience_mismatch_rejected` | Token whose `aud` ≠ `auth_resource` → 401. |
| `test_middleware.py::test_replayed_token_rejected` | Same `jti` twice → second is 401 (dev_jwt mode). |
| `test_verifier.py::test_oauth_unknown_issuer` | `iss` not in trusted AS list → 401. |
| `test_verifier.py::test_oauth_jwks_cache` | `respx`-mock the JWKS URL, assert second `verify()` does not refetch. |
| `test_verifier.py::test_dev_jwt_parity_with_a2a` | Same JWT accepted by both `skill_provider.auth.JwtVerifier` and `mcp_skill.auth.DevJwtVerifier`. |

### 6.2 Orchestrator tests

| Test | Asserts |
|---|---|
| `tests/test_mcp_client.py::test_dev_jwt_header_provider` | Header is `Bearer <signed-jwt>` with correct claims. |
| `tests/test_mcp_client.py::test_oauth_credential_construction` | `AuthCredential.oauth2.audience == mcp_url`. |
| `tests/test_mcp_client.py::test_disabled_returns_none` | `mcp_enabled=False` → `build_mcp_toolset` returns `None`. |

### 6.3 End-to-end smoke (manual, documented in `mcp_skill_server/README.md`)

```bash
# Terminal 1 - dev_jwt mode
MCP_SKILL_AUTH_MODE=dev_jwt \
MCP_SKILL_AUTH_RESOURCE=http://localhost:9443/mcp \
MCP_SKILL_AUTH_ISSUERS_DIR=./trusted_issuers \
python -m mcp_skill

# Terminal 2 - orchestrator with MCP enabled
ORCHESTRATOR_MCP_ENABLED=true \
ORCHESTRATOR_MCP_DEV_JWT=true \
ORCHESTRATOR_MCP_URL=http://localhost:9443/mcp \
python -m orchestrator invoke "Summarize: ..."
```

---

## 7. Deployment artifacts

### 7.1 Dockerfile

Identical pattern to `a2a_skill_provider/Dockerfile` — copy and change
the package name and exposed port (`9443`).

### 7.2 docker-compose update

Append to `docker-compose.yml`:

```yaml
  mcp_skill_server:
    build: ./mcp_skill_server
    image: mcp-skill-server:local
    environment:
      MCP_SKILL_AUTH_MODE: ${MCP_AUTH_MODE:-dev_jwt}
      MCP_SKILL_AUTH_RESOURCE: http://mcp_skill_server:9443/mcp
      MCP_SKILL_PUBLIC_BASE_URL: http://mcp_skill_server:9443
      MCP_SKILL_AUTH_ISSUERS_DIR: /app/trusted_issuers
    volumes:
      - ./deploy/trusted_issuers:/app/trusted_issuers:ro
    ports: ["9443:9443"]
    healthcheck:
      test: ["CMD", "python", "-c",
             "import urllib.request,sys;urllib.request.urlopen('http://127.0.0.1:9443/healthz',timeout=3);sys.exit(0)"]
      interval: 10s
      retries: 5
```

And add to the `orchestrator` service env:

```yaml
      ORCHESTRATOR_MCP_ENABLED: "true"
      ORCHESTRATOR_MCP_DEV_JWT: "true"
      ORCHESTRATOR_MCP_URL: http://mcp_skill_server:9443/mcp
```

### 7.3 Kubernetes (sketch)

* MCP server: same shape as the A2A skill provider Deployment + Service.
* For the prod `oauth` mode: a sidecar or initContainer is **not** needed
  — the orchestrator hits the AS directly. The MCP server only needs the
  AS's JWKS URL reachable.

---

## 8. Production rollout — choose your AS

| Option | Pros | Cons |
|---|---|---|
| **Auth0 / Okta / Microsoft Entra** | Hosted, dynamic registration, OIDC. | Per-MAU pricing; another vendor. |
| **Google Cloud IAM / Workload Identity Federation** | Native if you're on GCP; aligns with ADK's `GcpAuthProvider`. | GCP-coupled. |
| **Keycloak / Authentik (self-hosted)** | Open-source, full control. | You operate it. |
| **Cloud IAP / mTLS-only** | Simplest if you can rely on transport-layer identity. | No fine-grained scope auth; not technically MCP-spec compliant. |

Whatever you pick, the integration is:

1. Register the MCP server as an OAuth resource with `audience = <mcp-url>`.
2. Register the orchestrator as a confidential client with the
   `client_credentials` grant enabled.
3. Set on the orchestrator:
   * `ORCHESTRATOR_MCP_OAUTH_TOKEN_URL=<as token endpoint>`
   * `ORCHESTRATOR_MCP_OAUTH_CLIENT_ID=...`
   * `ORCHESTRATOR_MCP_OAUTH_CLIENT_SECRET=...` (from secret manager)
   * `ORCHESTRATOR_MCP_OAUTH_SCOPES=["knowledge.summarize", "knowledge.qa"]`
   * `ORCHESTRATOR_MCP_DEV_JWT=false`
4. Set on the MCP server:
   * `MCP_SKILL_AUTH_MODE=oauth`
   * `MCP_SKILL_AUTH_AUTHORIZATION_SERVERS=["https://auth.example.com"]`
   * `MCP_SKILL_AUTH_RESOURCE=https://mcp.example.com/mcp`
   * `MCP_SKILL_AUTH_REQUIRED_SCOPES=["knowledge.summarize", "knowledge.qa"]`

No code changes required between dev and prod — only the env.

---

## 9. Threat model — MCP specifics

| Threat | Mitigation |
|---|---|
| Token issued for service A replayed against MCP server B | RFC 8707 `resource` parameter — token's `aud` is bound to MCP server URL; verifier checks strict equality. |
| MCP server impersonates a known good service to harvest user tokens | The `aud` binding above + RFC 9728 metadata check at the client side. |
| AS compromised, signing keys rotated | JWKS auto-refresh on unknown `kid`; revocation via short token TTL + introspection (if used). |
| Tool with elevated privileges invoked without proper scope | Per-tool scope check in the verifier (or via `require_confirmation` + scope guard in `tools.py`). |
| Confused deputy: orchestrator forwards user-issued token to MCP server it shouldn't | Orchestrator uses its **own** client_credentials token, not user tokens. |
| Long-lived dev_jwt left on in prod | `auth_mode` enum forces explicit selection; CI grep guard in deploy pipeline. |

---

## 10. Code sharing between A2A and MCP

Both projects need:

* `JwtVerifier` + `ReplayCache` + `TrustedIssuerStore` (for dev_jwt mode).
* `JwtSigner` (orchestrator side).
* Logging config.
* Generate-keys script.

**Recommendation:** factor these into a small shared package
`a2a_mcp_common/` (a fourth top-level project, just a library), publish
nothing — both servers/orchestrator depend on it via path or workspace.
Concretely:

```
a2a_mcp_common/
└── src/a2a_mcp_common/
    ├── __init__.py
    ├── jwt_signer.py       # current orchestrator/auth/jwt_signer.py
    ├── jwt_verifier.py     # current skill_provider/auth/verifier.py
    ├── trust_store.py
    ├── replay_cache.py
    └── logging_config.py
```

Then each project's `pyproject.toml`:

```toml
dependencies = ["a2a-mcp-common @ file://../a2a_mcp_common"]
```

This is a refactor we'd do **before** adding MCP, so the
duplicate-trust-store risk doesn't double.

---

## 11. Step-by-step execution order

For the next implementation session, do these in order — each step is
mergeable on its own:

1. **Refactor** auth primitives into `a2a_mcp_common/`. Update both
   existing projects to depend on it. All existing tests must still pass.
2. **Scaffold** `mcp_skill_server/` per §3 layout.
3. Implement `tools.py` (FastMCP), `settings.py`, `__main__.py`.
4. Implement `auth/metadata.py` and middleware in `dev_jwt` mode only.
   Get the `test_metadata.py` + `test_middleware.py` suite green.
5. Implement `OAuthJwtVerifier` and `JwksClient`. Add `respx`-driven
   verifier tests.
6. Add `mcp_client.py` to the orchestrator. Wire into `build_agent`.
7. Update `docker-compose.yml`; smoke-test the dev_jwt round-trip.
8. Add the optional `oauth` mode env-config example for prod.
9. Document everything in `mcp_skill_server/README.md` and link from
   the top-level `README.md`.

Stop at step 7 to ship the POC; step 8–9 happen when the prod AS is
chosen.

---

## 12. Open questions to confirm before coding

1. **Which AS?** Pick once (see §8 table). Affects nothing in step 1–7
   but determines the prod env config and any tenant/realm setup.
2. **Per-tool scopes?** I've assumed `knowledge.summarize` /
   `knowledge.qa`. If we want finer-grained authorization (e.g. read vs
   write), define the scope catalog now.
3. **Resources, prompts, roots?** This plan only exposes *tools*. If we
   want to surface the corpus as MCP **resources** (so the orchestrator's
   LLM can browse them) — straightforward extension; add `@mcp.resource`
   in `tools.py` and turn on `use_mcp_resources=True` on the
   `McpToolset` client side.
4. **Multi-tenancy?** Today the orchestrator has one identity. If we
   need per-end-user delegation, switch the prod flow from
   `client_credentials` to `authorization_code` + PKCE and propagate
   user tokens — much bigger change in the orchestrator.

---

## References

* [Authorization — Model Context Protocol (current draft)](https://modelcontextprotocol.io/specification/draft/basic/authorization)
* [MCP Spec Updates from June 2025 — Auth0 blog](https://auth0.com/blog/mcp-specs-update-all-about-auth/)
* [The New MCP Authorization Specification — OAuth 2.1 + Resource Indicators](https://dasroot.net/posts/2026/04/mcp-authorization-specification-oauth-2-1-resource-indicators/)
* [MCP, OAuth 2.1, PKCE, and the Future of AI Authorization — Aembit](https://aembit.io/blog/mcp-oauth-2-1-pkce-and-the-future-of-ai-authorization/)
* [Authentication and authorization in MCP — Stack Overflow blog](https://stackoverflow.blog/2026/01/21/is-that-allowed-authentication-and-authorization-in-model-context-protocol/)
* [ADK MCP tools docs](https://google.github.io/adk-docs/tools-custom/mcp-tools/)
* [ADK PR #2061 — OAuth2 client credentials in MCPToolset](https://github.com/google/adk-python/pull/2061)
* [RFC 9728 — OAuth 2.0 Protected Resource Metadata](https://datatracker.ietf.org/doc/html/rfc9728)
* [RFC 8707 — Resource Indicators for OAuth 2.0](https://datatracker.ietf.org/doc/html/rfc8707)
* [RFC 7591 — Dynamic Client Registration](https://datatracker.ietf.org/doc/html/rfc7591)
* [RFC 8414 — Authorization Server Metadata](https://datatracker.ietf.org/doc/html/rfc8414)

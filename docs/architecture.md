# Architecture

Two cooperating ADK agents using A2A protocol 0.3 (the version bundled with
ADK 1.31). Each project is self-contained and could live in its own GitHub
repo; they only share the on-the-wire A2A contract and the AgentCard schema.

```
┌─────────────────────────┐                 ┌──────────────────────────┐
│  a2a_orchestrator       │                 │  a2a_skill_provider       │
│  (this is the "client") │                 │  (this is the "server")  │
│                         │                 │                          │
│  ┌─────────────────┐    │                 │   ┌───────────────────┐  │
│  │ ADK LlmAgent    │    │   JSON-RPC      │   │ ADK LlmAgent      │  │
│  │ "orchestrator"  │    │ + Bearer JWT    │   │ "knowledge_       │  │
│  │                 │    │ (RS256)         │   │  assistant"       │  │
│  │ sub_agents=[    │    │                 │   │                   │  │
│  │   RemoteA2a─────┼───►│  HTTPS / 8443  ─┼──►│ to_a2a(...)       │  │
│  │     Agent       │    │                 │   │  + JwtBearer      │  │
│  │ ]               │    │                 │   │    Middleware     │  │
│  └─────────────────┘    │                 │   └───────────────────┘  │
│                         │                 │                          │
│  httpx.AsyncClient(     │                 │   trusted_issuers/       │
│    auth=JwtBearerAuth(  │                 │     orchestrator-prod    │
│      JwtSigner(...)     │                 │       .pub               │
│    )                    │                 │                          │
│  )                      │                 │   ReplayCache(jti)       │
└─────────────────────────┘                 └──────────────────────────┘
```

## Discovery

The orchestrator (or any A2A client) reads
`<skill_provider>/.well-known/agent-card.json` to learn:

* the endpoint URL,
* the supported skills (`summarize_text`, `answer_question`),
* the security schemes (`agent_jwt` = HTTP bearer, JWT),
* the security requirement (`[{ "agent_jwt": [] }]`).

ADK 1.31 uses `/.well-known/agent-card.json` as the canonical path. The card
is served unauthenticated (per spec) so peers can introspect before
attempting auth.

## Authentication

Server-to-server signed-JWT bearer. See [auth.md](auth.md).

## Failure modes & responses

| Condition | Response |
|---|---|
| Missing `Authorization` header | 401 `missing bearer token` |
| Untrusted issuer | 401 `unknown issuer ...` |
| Expired token | 401 `Signature has expired` |
| Audience mismatch | 401 `Invalid audience` |
| Replayed `jti` | 401 `jti ... has already been used (replay)` |
| Disallowed `alg` (e.g. HS256) | 401 `disallowed alg ...` |
| Token lifetime > server cap | 401 `token lifetime ...` |

## Components

### a2a_skill_provider
* `skill_provider.agent` — ADK `LlmAgent` with two tools.
* `skill_provider.card` — AgentCard with `security_schemes` advertising JWT bearer.
* `skill_provider.server` — wires `to_a2a()` + `JwtBearerMiddleware` + `/healthz`.
* `skill_provider.auth` — `JwtVerifier`, `TrustedIssuerStore`, `ReplayCache`.
* `skill_provider.__main__` — uvicorn driver.

### a2a_orchestrator
* `orchestrator.agent` — ADK `LlmAgent` with a `RemoteA2aAgent` sub-agent.
* `orchestrator.auth.jwt_signer` — `JwtSigner` + `JwtBearerAuth` (httpx flow).
* `orchestrator.__main__` — `discover` / `invoke` / `chat` CLI.

# Agent-to-Agent (A2A) — Productionized ADK Integration

This repository contains a **production-grade A2A integration** between two
Google ADK agents:

* **`a2a_skill_provider/`** — the *server*. An ADK `Knowledge Assistant`
  agent exposed over A2A protocol 0.3 with a JWT-bearer-authenticated
  AgentCard.
* **`a2a_orchestrator/`** — the *client*. A separate ADK orchestrator agent
  that resolves the skill provider's `/.well-known/agent-card.json`, mints
  short-lived signed JWTs from its private key, and delegates work via
  `RemoteA2aAgent`.

Both projects are self-contained (their own `pyproject.toml`, Dockerfile,
tests, README) and are designed to be split into independent GitHub repos.

## Versions targeted

| Component | Version | Why |
|---|---|---|
| Google ADK (Python) | **1.31.1** (April 2026) | Latest 1.31 line; ships `to_a2a()` and `RemoteA2aAgent`. |
| a2a-sdk | **0.3.26** | The protocol version ADK 1.31 ships against. (a2a-sdk 1.0+ exists but ADK 1.31's A2A glue is wired against 0.3.) |
| A2A protocol | **0.3.0** | Advertised in the AgentCard's `protocolVersion` field. |
| Python | 3.11+ | |

## Architecture (TL;DR)

```
[orchestrator ADK agent]  ──signed JWT──►  [skill_provider ADK agent over A2A]
   ▲ private key                              ▲ trusted public-key registry
   │                                          │ + replay cache + audience check
   └─ resolves /.well-known/agent-card.json ──┘
```

Full diagrams and threat model in [`docs/architecture.md`](docs/architecture.md)
and [`docs/auth.md`](docs/auth.md).

> **Roadmap — MCP integration.** A detailed implementation plan for
> adding a parallel MCP skill server (with native MCP authorization:
> OAuth 2.1 + RFC 8707 resource indicators) is captured in
> [`docs/mcp_integration_plan.md`](docs/mcp_integration_plan.md). It's a
> ready-to-execute spec — file paths, ADK API signatures, test matrix,
> docker-compose updates, and a step-by-step rollout order.

## Quickstart

```bash
# 0. Pre-reqs: python 3.11+, openssl, docker (optional), GOOGLE_API_KEY env.

# 1. Generate a keypair for the orchestrator.
./a2a_orchestrator/scripts/generate_keys.sh orchestrator-local ./deploy/keys

# 2. Trust the orchestrator's public key on the skill provider.
cp ./deploy/keys/orchestrator-local.pub ./deploy/trusted_issuers/

# 3. Stand up both services with docker-compose.
export GOOGLE_API_KEY=...
docker compose up --build -d skill_provider
docker compose run --rm orchestrator invoke "Summarize: ..."
```

Or run them locally without docker — see each project's README.

## Authentication

Server-to-server **signed JWT bearer (RS256)**, advertised through the
AgentCard's `securitySchemes`:

```jsonc
"securitySchemes": {
  "agent_jwt": {
    "type": "http",
    "scheme": "bearer",
    "bearerFormat": "JWT"
  }
},
"security": [{ "agent_jwt": [] }]
```

The orchestrator mints a fresh JWT per request (≤5 min lifetime, unique
`jti`). The skill provider verifies the signature against a configured
trusted-issuer public-key registry, validates `aud`/`exp`, and rejects
replays. Optional mTLS layered on top. Rationale and threat coverage in
[`docs/auth.md`](docs/auth.md).

## Tests

```bash
( cd a2a_skill_provider && pytest -q )
( cd a2a_orchestrator   && pytest -q )
```

The skill-provider test suite includes an end-to-end JWT round-trip
(orchestrator's `JwtSigner` -> skill provider's `JwtVerifier`) plus a
TestClient suite that hits the assembled Starlette app with valid,
expired, replayed, audience-mismatched, and untrusted-issuer tokens.

## Production hardening

See [`docs/deploy.md`](docs/deploy.md). Highlights:

* TLS / mTLS termination in front of the skill provider.
* Redis-backed `ReplayCache` for multi-replica deployments.
* Private keys from a secret manager, never baked into images.
* Scope-based authorization on the JWT `scope` claim (reserved hook).
* Structured logging (structlog → JSON) + metrics on auth outcomes.

## Legacy demos

The original learning-oriented examples remain in the tree for reference:

* `a2a_simple/` — minimal "hello world" A2A agent.
* `a2a_friend_scheduling/` — multi-agent friend-scheduling demo.

These pre-date the productionized layout, are **not** authenticated, and are
not intended for production use.

## References

- Google ADK A2A docs: https://google.github.io/adk-docs/a2a/
- A2A protocol: https://a2a-protocol.org/
- a2a-python SDK: https://github.com/a2aproject/a2a-python

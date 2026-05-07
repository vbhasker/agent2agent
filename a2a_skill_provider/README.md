# a2a-skill-provider

Production A2A *skill provider* built on **Google ADK 1.31.1** + **a2a-sdk
0.3.26** (A2A protocol **0.3**). Exposes an ADK agent (`Knowledge Assistant`)
over A2A JSON-RPC, with **server-to-server signed-JWT bearer authentication**
and an AgentCard that advertises the security scheme so any conformant A2A
client can discover and authenticate automatically.

## Skills

| Skill ID | Description |
|---|---|
| `summarize_text` | Extractive summarization of a passage. |
| `answer_question` | Question answering, optionally grounded in supplied context. |

## Authentication: JWT Bearer (private_key_jwt-style)

* Each peer (orchestrator) holds an RSA-2048 keypair.
* The peer mints a short-lived (≤5 min) JWT per request with claims
  `iss`, `sub`, `aud`, `iat`, `exp`, `jti` and (optionally) `scope`.
* This server verifies the signature against a registry of trusted public
  keys and enforces `aud == SKILL_PROVIDER_AUTH_AUDIENCE`,
  expiry, lifetime cap, and a no-replay constraint on `jti`.
* The AgentCard at `/.well-known/agent-card.json` advertises the scheme:

  ```json
  "securitySchemes": {
    "agent_jwt": {
      "type": "http", "scheme": "bearer", "bearerFormat": "JWT",
      "description": "..."
    }
  },
  "security": [{ "agent_jwt": [] }]
  ```

mTLS is supported as an additional defense layer — set
`SKILL_PROVIDER_TLS_*` env vars to enable.

## Quickstart (local dev)

```bash
# 1. Install
uv venv && source .venv/bin/activate
uv pip install -e .

# 2. Generate a peer keypair and trust its public key.
./scripts/generate_keys.sh orchestrator-local ./keys
mkdir -p ./trusted_issuers
cp ./keys/orchestrator-local.pub ./trusted_issuers/

# 3. Configure
cp .env.example .env
$EDITOR .env   # set GOOGLE_API_KEY at minimum

# 4. Run
python -m skill_provider
# Listens on http://0.0.0.0:8443
```

The card is publicly accessible (per A2A spec); JSON-RPC calls require a
valid `Authorization: Bearer <jwt>`.

## Endpoints

| Path | Auth | Description |
|---|---|---|
| `GET /healthz` | public | Liveness probe |
| `GET /.well-known/agent-card.json` | public | AgentCard discovery (per A2A 0.3) |
| `POST /` | **required** | A2A JSON-RPC (e.g. `message/send`, `tasks/list`, …) |

## Configuration (env vars)

See [`.env.example`](.env.example) for the full set; key ones:

| Var | Purpose |
|---|---|
| `SKILL_PROVIDER_PUBLIC_BASE_URL` | URL embedded in AgentCard. |
| `SKILL_PROVIDER_AUTH_AUDIENCE` | Required `aud` claim on inbound JWTs. |
| `SKILL_PROVIDER_AUTH_ISSUERS_DIR` | Directory of `<iss>.pub` PEM files. |
| `SKILL_PROVIDER_AUTH_MAX_TOKEN_LIFETIME_SECONDS` | Hard cap on `exp - iat` (default 600). |
| `SKILL_PROVIDER_TLS_CERT_FILE` / `_KEY_FILE` | Enables HTTPS. |
| `SKILL_PROVIDER_TLS_CLIENT_CA_FILE` | If set, enforces mTLS. |

## Tests

```bash
uv pip install -e .[dev]
pytest -q
```

## Production checklist

- [ ] Run behind TLS termination (or set `SKILL_PROVIDER_TLS_*`).
- [ ] Mount `trusted_issuers/` from a secret manager / config map.
- [ ] Replace `ReplayCache` with a Redis-backed implementation for
      multi-replica deployments.
- [ ] Enable mTLS for additional transport-layer authentication if your
      threat model requires it.
- [ ] Forward structured logs to your central log sink.
- [ ] Front with a rate-limiter / WAF.

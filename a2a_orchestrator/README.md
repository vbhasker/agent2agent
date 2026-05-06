# a2a-orchestrator

Production A2A **orchestrator** agent. Built on **Google ADK 1.31.1** +
**a2a-sdk 0.3.26**. Discovers a remote skill provider via its
[`/.well-known/agent-card.json`](https://a2a-protocol.org/) and delegates work
to it over A2A JSON-RPC, authenticating with a **signed JWT bearer**
(private_key_jwt-style RSA-2048).

## How it works

```
                ┌────────────────────────┐
   user ──CLI──►│   Orchestrator (ADK)   │
                │   model: gemini-2.5    │
                │                        │
                │  RemoteA2aAgent ───────┼──► JWT-signed httpx ──► Skill Provider
                │                        │   Authorization: Bearer <jwt>
                └────────────────────────┘
```

* The orchestrator is an ADK `LlmAgent` whose only sub-agent is a
  `RemoteA2aAgent` pointed at the skill provider's well-known agent card.
* The httpx client passed into `RemoteA2aAgent` has a custom
  [`JwtBearerAuth`](src/orchestrator/auth/jwt_signer.py) flow — every
  outbound HTTP request gets a fresh signed JWT minted from the
  orchestrator's private key. The token lives at most
  `ORCHESTRATOR_JWT_LIFETIME_SECONDS` (default 5 min).
* If you also configure mTLS env vars, the same httpx client adds a client
  certificate at the TLS layer.

## Quickstart (local dev)

```bash
# 1. Install
uv venv && source .venv/bin/activate
uv pip install -e .

# 2. Generate this orchestrator's keypair.
./scripts/generate_keys.sh orchestrator-local ./keys

# 3. Hand the *public* key to the skill provider:
#    cp ./keys/orchestrator-local.pub ../a2a_skill_provider/trusted_issuers/

# 4. Configure
cp .env.example .env
$EDITOR .env  # set GOOGLE_API_KEY, SKILL_PROVIDER_URL, CLIENT_ID

# 5. Use it
python -m orchestrator discover                          # fetch agent card
python -m orchestrator invoke "Summarize: ..."           # one-shot
python -m orchestrator chat                              # interactive
```

## Configuration

See [`.env.example`](.env.example). Highlights:

| Var | Purpose |
|---|---|
| `ORCHESTRATOR_SKILL_PROVIDER_URL` | Base URL of the skill provider. |
| `ORCHESTRATOR_SKILL_PROVIDER_AUDIENCE` | Value put in JWT `aud` claim. |
| `ORCHESTRATOR_CLIENT_ID` | JWT `iss`/`sub`. Must match a `<iss>.pub` on the server. |
| `ORCHESTRATOR_PRIVATE_KEY_FILE` | PEM private key used to sign JWTs. |
| `ORCHESTRATOR_JWT_ALGORITHM` | `RS256` (default), `RS384`, `RS512`, `ES256`, `ES384`. |
| `ORCHESTRATOR_JWT_LIFETIME_SECONDS` | ≤ skill-provider's max (default 300). |
| `ORCHESTRATOR_TLS_CLIENT_CERT_FILE` / `_KEY_FILE` | Enables mTLS. |

## Tests

```bash
uv pip install -e .[dev]
pytest -q
```

## Production checklist

- [ ] Source the private key from a secret manager — not from a baked-in file.
- [ ] Rotate the keypair periodically; the trust store is just a directory of
      PEMs so rotation is a file swap.
- [ ] Pin the skill-provider's TLS cert (e.g. via `ORCHESTRATOR_TLS_CA_BUNDLE_FILE`)
      to defeat MITM even before the JWT verification kicks in.
- [ ] Set `ORCHESTRATOR_JWT_LIFETIME_SECONDS` as low as your clock-skew budget
      allows (60–120s is a good prod default).
- [ ] If running multiple orchestrator replicas, give each its own client_id
      so logs/audits are attributable.

# Authentication

We use **server-to-server signed JWT bearer** auth (a.k.a. private_key_jwt /
self-signed JWT assertions). It maps cleanly onto A2A 0.3's
`HTTPAuthSecurityScheme(scheme="bearer", bearerFormat="JWT")`, requires no
shared secrets, and gives us per-request, short-lived credentials with
unique replay protection — all without standing up an OAuth provider.

## Why this scheme

| Option | Pros | Cons |
|---|---|---|
| **Signed JWT bearer** ✅ | Asymmetric, no shared secrets. Short-lived (≤5 min). Replay-resistant via `jti`. Native to A2A `HTTPAuthSecurityScheme`. | Needs key distribution. |
| OAuth2 client credentials | Standard, integrates with existing IdPs. | Requires an external authorization server. Token endpoint = extra hop. |
| API key | Simplest. | Symmetric secret, no rotation primitive, no per-request freshness. |
| mTLS | Strongest transport-layer auth. | Operationally heavier. We support it as a *complement*, not a replacement. |

## Token format

| Claim | Required | Notes |
|---|---|---|
| `iss` | yes | Client identifier. Must match a `<iss>.pub` in the server's trusted issuers directory. |
| `sub` | yes | Same as `iss` for service-to-service. |
| `aud` | yes | Must equal `SKILL_PROVIDER_AUTH_AUDIENCE`. |
| `iat` | yes | Issued-at. |
| `exp` | yes | Expiry. `exp - iat` must be ≤ `SKILL_PROVIDER_AUTH_MAX_TOKEN_LIFETIME_SECONDS` (default 600). |
| `jti` | yes | Unique nonce. Re-use within the replay-cache TTL is a 401. |
| `nbf` | optional | Not-before. |
| `scope` | optional | Space-separated scopes. Reserved for per-skill authorization. |

Algorithm: one of `RS256 RS384 RS512 ES256 ES384`. `none` and `HS*` (symmetric)
are explicitly rejected.

## Trust establishment

```
+ orchestrator-prod creates a keypair locally
+ skill provider receives orchestrator-prod.pub via secret manager / config map
+ skill provider drops the file into trusted_issuers/orchestrator-prod.pub
+ skill provider restarts (or hot-reloads via TrustedIssuerStore.reload())
+ orchestrator-prod can now mint JWTs that the server accepts
```

Rotation = drop a new pub file, switch the orchestrator's private key, ride
the overlap window, then remove the old pub file.

## Replay protection

`jti` is recorded with TTL = min(`exp`, `now + auth_replay_cache_ttl_seconds`).
The default in-memory cache is fine for a single-replica deployment; for
multiple replicas swap `ReplayCache` for a Redis-backed implementation that
exposes the same `check_and_record(jti, exp)` interface.

## TLS / mTLS

* The skill provider can serve TLS directly (`SKILL_PROVIDER_TLS_CERT_FILE` /
  `_KEY_FILE`) or sit behind a TLS-terminating proxy (recommended in prod).
* mTLS is enabled by setting `SKILL_PROVIDER_TLS_CLIENT_CA_FILE` —
  uvicorn then requires every client to present a cert signed by that CA.
* Orchestrator-side mTLS via `ORCHESTRATOR_TLS_CLIENT_CERT_FILE` /
  `_KEY_FILE`. CA-pinning via `ORCHESTRATOR_TLS_CA_BUNDLE_FILE`.
* JWT auth is enforced **in addition to** mTLS — they protect different
  layers (peer machine vs peer agent identity).

## Threat coverage

| Threat | Mitigation |
|---|---|
| Stolen token replayed | `jti` cache + short `exp`. |
| Stolen long-lived secret | None — there isn't one. Key is private to the orchestrator host; rotate via key swap. |
| Token forwarding to wrong service | `aud` claim validation. |
| Algorithm confusion (HS256 with RSA pubkey) | Allowlist of asymmetric algs only. |
| Long-lived self-signed token | Server-side `max_token_lifetime_seconds` cap. |
| Untrusted peer | Server only loads keys from `trusted_issuers/`. |
| Network MITM | TLS (with optional cert pinning + mTLS). |

## Sample inbound token (decoded)

```json
{
  "iss": "orchestrator-prod",
  "sub": "orchestrator-prod",
  "aud": "https://skills.example.com",
  "iat": 1746518400,
  "nbf": 1746518400,
  "exp": 1746518700,
  "jti": "f4e0c1b8a4f7416b9d6f7a3a8e2d1cba",
  "scope": "knowledge.read"
}
```

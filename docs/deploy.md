# Deployment

## Local docker-compose

```bash
# 1. Generate a keypair for the orchestrator and trust its public key.
./a2a_orchestrator/scripts/generate_keys.sh orchestrator-local ./deploy/keys
cp ./deploy/keys/orchestrator-local.pub ./deploy/trusted_issuers/

# 2. Set GOOGLE_API_KEY (consumed by both services).
export GOOGLE_API_KEY=...

# 3. Bring up the skill provider.
docker compose up --build -d skill_provider
docker compose logs -f skill_provider

# 4. Run the orchestrator.
docker compose run --rm orchestrator invoke "Summarize: A2A is a protocol for ..."
docker compose run --rm orchestrator chat
```

The compose file mounts `./deploy/keys` and `./deploy/trusted_issuers`
read-only, so secrets stay out of the image.

## Kubernetes (sketch)

* Skill provider:
  * Deployment with two replicas behind a Service on `:8443`.
  * Mount `trusted_issuers/` from a `ConfigMap` (or a CSI-Secret-Store sync).
  * `SKILL_PROVIDER_GOOGLE_API_KEY` from a `Secret`.
  * `livenessProbe`/`readinessProbe` -> `GET /healthz`.
  * Replace `ReplayCache` with a Redis-backed implementation
    (point `auth.verifier.JwtVerifier` at it via constructor injection)
    so multiple replicas share replay state.
* Orchestrator:
  * Deployment, one replica per logical workflow (or a Job for batch).
  * `ORCHESTRATOR_PRIVATE_KEY_FILE` mounted from a `Secret`.
  * Network policy allowlists egress to the skill-provider's Service only.

## Key rotation

1. Generate `orchestrator-prod.next.key` + `.pub`.
2. Drop the new `.pub` into the skill provider's `trusted_issuers/` (it
   accepts both keys during the rollover window).
3. Roll the orchestrator to use the new private key.
4. Remove the old `.pub` after one safe rotation period.

## Production hardening checklist

- [ ] TLS or mTLS terminated in front of the skill provider.
- [ ] Replay cache backed by Redis (or similar) for multi-replica.
- [ ] Centralized log pipeline (structlog -> JSON -> Loki/Cloud Logging).
- [ ] Metrics: emit `auth_accepted_total{iss=...}`, `auth_rejected_total{reason=...}`.
- [ ] Trace headers preserved end-to-end.
- [ ] Rate limiting at the ingress layer.
- [ ] Scope-based authorization (use the JWT `scope` claim to gate skills).
- [ ] Rotate keys quarterly; document rollover playbook.

#!/usr/bin/env bash
# Generate an RSA-2048 keypair for an A2A peer.
#
# Usage:
#   ./scripts/generate_keys.sh <client_id> [out_dir]
#
# Output:
#   <out_dir>/<client_id>.key  - private key (PEM, PKCS#8) - keep secret
#   <out_dir>/<client_id>.pub  - public key (PEM, SubjectPublicKeyInfo)
#
# Distribute the .pub file to the skill provider's $SKILL_PROVIDER_AUTH_ISSUERS_DIR.
# Distribute the .key file to its owning orchestrator only - never commit it.
set -euo pipefail

CLIENT_ID="${1:?client_id is required, e.g. 'orchestrator-prod'}"
OUT_DIR="${2:-./keys}"
mkdir -p "$OUT_DIR"

KEY_FILE="$OUT_DIR/${CLIENT_ID}.key"
PUB_FILE="$OUT_DIR/${CLIENT_ID}.pub"

if [[ -e "$KEY_FILE" || -e "$PUB_FILE" ]]; then
  echo "refusing to overwrite existing $KEY_FILE / $PUB_FILE" >&2
  exit 1
fi

openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$KEY_FILE"
chmod 600 "$KEY_FILE"
openssl pkey -in "$KEY_FILE" -pubout -out "$PUB_FILE"

cat <<EOF
generated:
  private key  -> $KEY_FILE   (chmod 600, treat as secret)
  public  key  -> $PUB_FILE   (drop into skill-provider trusted_issuers/)
EOF

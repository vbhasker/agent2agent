"""Trusted issuer registry.

Holds the public keys of the orchestrator (and any other peer) clients that we
will accept JWT assertions from. In production this should be backed by a
secret manager or a JWKS endpoint; for the POC we read from a directory.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Mapping

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.types import PublicKeyTypes

logger = logging.getLogger(__name__)


class TrustedIssuerStore:
    """Maps issuer-id -> public key.

    Files in ``directory`` ending in ``.pub`` or ``.pem`` are loaded; the
    issuer id is the file stem (so ``orchestrator-prod.pub`` -> issuer id
    ``orchestrator-prod``).
    """

    def __init__(self, directory: Path):
        self._directory = directory
        self._keys: dict[str, PublicKeyTypes] = {}
        self.reload()

    def reload(self) -> None:
        keys: dict[str, PublicKeyTypes] = {}
        if not self._directory.exists():
            logger.warning(
                "trusted issuers directory %s does not exist; no peers will be accepted",
                self._directory,
            )
            self._keys = {}
            return
        for path in sorted(self._directory.iterdir()):
            if path.suffix not in {".pub", ".pem"}:
                continue
            try:
                key = serialization.load_pem_public_key(path.read_bytes())
            except Exception as exc:
                logger.error("failed to load trusted public key %s: %s", path, exc)
                continue
            keys[path.stem] = key
            logger.info("loaded trusted issuer '%s' from %s", path.stem, path)
        self._keys = keys

    def public_key(self, issuer: str) -> PublicKeyTypes | None:
        return self._keys.get(issuer)

    def issuers(self) -> Mapping[str, PublicKeyTypes]:
        return dict(self._keys)

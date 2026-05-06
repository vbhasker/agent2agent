"""Signs short-lived JWTs and exposes them as an httpx ``Auth`` flow.

This is the client-side counterpart to the skill provider's JWT verifier.
We mint a fresh assertion per request so a leaked token has at most
``lifetime_seconds`` of validity (default 5 minutes).
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Generator
from pathlib import Path
from typing import Iterable

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.types import PrivateKeyTypes


def load_private_key(path: Path, passphrase: str | None = None) -> PrivateKeyTypes:
    """Load a PEM-encoded private key from disk."""
    pem = path.read_bytes()
    pwd = passphrase.encode() if passphrase else None
    return serialization.load_pem_private_key(pem, password=pwd)


class JwtSigner:
    """Mints short-lived signed JWTs for outbound A2A calls."""

    def __init__(
        self,
        *,
        private_key: PrivateKeyTypes,
        algorithm: str,
        issuer: str,
        audience: str,
        subject: str | None = None,
        lifetime_seconds: int = 300,
        scopes: Iterable[str] = (),
        key_id: str | None = None,
    ):
        self._private_key = private_key
        self._algorithm = algorithm
        self._issuer = issuer
        self._subject = subject or issuer
        self._audience = audience
        self._lifetime = lifetime_seconds
        self._scope = " ".join(scopes)
        self._key_id = key_id

    def mint(self) -> str:
        now = int(time.time())
        payload = {
            "iss": self._issuer,
            "sub": self._subject,
            "aud": self._audience,
            "iat": now,
            "nbf": now,
            "exp": now + self._lifetime,
            "jti": uuid.uuid4().hex,
        }
        if self._scope:
            payload["scope"] = self._scope
        headers = {"kid": self._key_id} if self._key_id else None
        return jwt.encode(payload, self._private_key, algorithm=self._algorithm, headers=headers)


class JwtBearerAuth(httpx.Auth):
    """httpx auth flow that adds a freshly-minted JWT to every request."""

    requires_request_body = False
    requires_response_body = False

    def __init__(self, signer: JwtSigner):
        self._signer = signer

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        request.headers["Authorization"] = f"Bearer {self._signer.mint()}"
        yield request

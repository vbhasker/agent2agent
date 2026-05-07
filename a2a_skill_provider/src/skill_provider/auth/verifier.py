"""JWT verification, replay protection and authenticated-client model."""

from __future__ import annotations

import time
from dataclasses import dataclass
from threading import Lock

import jwt
from jwt.exceptions import InvalidTokenError

from .trust_store import TrustedIssuerStore

ALLOWED_ALGORITHMS = ("RS256", "RS384", "RS512", "ES256", "ES384")


class JwtVerificationError(Exception):
    """Raised when an inbound JWT fails verification."""


@dataclass(frozen=True)
class AuthenticatedClient:
    """Identity extracted from a verified JWT, attached to request.state."""

    issuer: str
    subject: str
    scopes: tuple[str, ...]
    jti: str
    expires_at: int


class ReplayCache:
    """Rejects re-use of the same JWT id (jti) within a TTL window.

    Process-local; for a multi-replica deployment swap in a Redis-backed
    implementation that exposes the same ``check_and_record`` method.
    """

    def __init__(self, ttl_seconds: int):
        self._ttl = ttl_seconds
        self._seen: dict[str, int] = {}
        self._lock = Lock()

    def check_and_record(self, jti: str, expires_at: int) -> None:
        now = int(time.time())
        with self._lock:
            self._evict(now)
            if jti in self._seen:
                raise JwtVerificationError(f"jti {jti!r} has already been used (replay)")
            self._seen[jti] = min(expires_at, now + self._ttl)

    def _evict(self, now: int) -> None:
        expired = [k for k, exp in self._seen.items() if exp <= now]
        for k in expired:
            self._seen.pop(k, None)


class JwtVerifier:
    """Verifies JWTs against a TrustedIssuerStore and a ReplayCache."""

    def __init__(
        self,
        issuer_store: TrustedIssuerStore,
        audience: str,
        replay_cache: ReplayCache,
        clock_skew_seconds: int = 30,
        max_token_lifetime_seconds: int = 600,
    ):
        self._issuers = issuer_store
        self._audience = audience
        self._replay = replay_cache
        self._leeway = clock_skew_seconds
        self._max_lifetime = max_token_lifetime_seconds

    def verify(self, token: str) -> AuthenticatedClient:
        try:
            unverified = jwt.get_unverified_header(token)
            unverified_payload = jwt.decode(token, options={"verify_signature": False})
        except InvalidTokenError as exc:
            raise JwtVerificationError(f"malformed JWT: {exc}") from exc

        alg = unverified.get("alg")
        if alg not in ALLOWED_ALGORITHMS:
            raise JwtVerificationError(f"disallowed alg {alg!r}")

        issuer = unverified_payload.get("iss")
        if not issuer:
            raise JwtVerificationError("missing 'iss' claim")
        public_key = self._issuers.public_key(issuer)
        if public_key is None:
            raise JwtVerificationError(f"unknown issuer {issuer!r}")

        try:
            payload = jwt.decode(
                token,
                public_key,
                algorithms=[alg],
                audience=self._audience,
                issuer=issuer,
                leeway=self._leeway,
                options={"require": ["exp", "iat", "iss", "aud", "sub", "jti"]},
            )
        except InvalidTokenError as exc:
            raise JwtVerificationError(str(exc)) from exc

        # Bound the token lifetime - reject long-lived assertions even if
        # the issuer signed them.
        iat = int(payload["iat"])
        exp = int(payload["exp"])
        if exp - iat > self._max_lifetime:
            raise JwtVerificationError(
                f"token lifetime {exp - iat}s exceeds max {self._max_lifetime}s"
            )

        jti = payload["jti"]
        self._replay.check_and_record(jti, exp)

        scopes_raw = payload.get("scope") or payload.get("scopes") or ""
        if isinstance(scopes_raw, str):
            scopes = tuple(s for s in scopes_raw.split() if s)
        else:
            scopes = tuple(scopes_raw)

        return AuthenticatedClient(
            issuer=issuer,
            subject=str(payload["sub"]),
            scopes=scopes,
            jti=jti,
            expires_at=exp,
        )

"""End-to-end JWT signing + verification tests.

Mints JWTs with the orchestrator's ``JwtSigner`` and verifies them with the
skill provider's ``JwtVerifier`` - the same code paths that run in production.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from orchestrator.auth import JwtSigner
from skill_provider.auth import (
    JwtVerificationError,
    JwtVerifier,
    ReplayCache,
    TrustedIssuerStore,
)

AUDIENCE = "https://skills.example.com"


def _generate_keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_key, public_pem


@pytest.fixture
def issuer_dir(tmp_path: Path) -> Path:
    d = tmp_path / "trusted"
    d.mkdir()
    return d


@pytest.fixture
def trusted_keypair(issuer_dir: Path):
    private_key, public_pem = _generate_keypair()
    (issuer_dir / "orchestrator-test.pub").write_bytes(public_pem)
    return private_key


def _build_signer(private_key, *, lifetime=300, issuer="orchestrator-test"):
    return JwtSigner(
        private_key=private_key,
        algorithm="RS256",
        issuer=issuer,
        subject=issuer,
        audience=AUDIENCE,
        lifetime_seconds=lifetime,
        scopes=("knowledge.read",),
    )


def _build_verifier(issuer_dir: Path, *, max_lifetime=600):
    return JwtVerifier(
        issuer_store=TrustedIssuerStore(issuer_dir),
        audience=AUDIENCE,
        replay_cache=ReplayCache(ttl_seconds=600),
        clock_skew_seconds=10,
        max_token_lifetime_seconds=max_lifetime,
    )


def test_happy_path(issuer_dir, trusted_keypair):
    token = _build_signer(trusted_keypair).mint()
    client = _build_verifier(issuer_dir).verify(token)
    assert client.issuer == "orchestrator-test"
    assert client.subject == "orchestrator-test"
    assert "knowledge.read" in client.scopes


def test_replay_rejected(issuer_dir, trusted_keypair):
    token = _build_signer(trusted_keypair).mint()
    verifier = _build_verifier(issuer_dir)
    verifier.verify(token)
    with pytest.raises(JwtVerificationError, match="replay"):
        verifier.verify(token)


def test_audience_mismatch(issuer_dir, trusted_keypair):
    signer = JwtSigner(
        private_key=trusted_keypair,
        algorithm="RS256",
        issuer="orchestrator-test",
        audience="https://wrong-audience.example.com",
        lifetime_seconds=120,
    )
    with pytest.raises(JwtVerificationError):
        _build_verifier(issuer_dir).verify(signer.mint())


def test_unknown_issuer_rejected(issuer_dir, trusted_keypair):
    signer = _build_signer(trusted_keypair, issuer="rogue-orchestrator")
    with pytest.raises(JwtVerificationError, match="unknown issuer"):
        _build_verifier(issuer_dir).verify(signer.mint())


def test_signature_mismatch(issuer_dir, trusted_keypair):
    # An attacker signs with a different key but claims to be the trusted issuer.
    other_key, _ = _generate_keypair()
    signer = JwtSigner(
        private_key=other_key,
        algorithm="RS256",
        issuer="orchestrator-test",
        audience=AUDIENCE,
        lifetime_seconds=120,
    )
    with pytest.raises(JwtVerificationError):
        _build_verifier(issuer_dir).verify(signer.mint())


def test_lifetime_cap_enforced(issuer_dir, trusted_keypair):
    signer = _build_signer(trusted_keypair, lifetime=2000)
    with pytest.raises(JwtVerificationError, match="lifetime"):
        _build_verifier(issuer_dir, max_lifetime=600).verify(signer.mint())


def test_expired_token_rejected(issuer_dir, trusted_keypair):
    # lifetime of -10s = already expired, well outside the leeway.
    signer = JwtSigner(
        private_key=trusted_keypair,
        algorithm="RS256",
        issuer="orchestrator-test",
        audience=AUDIENCE,
        lifetime_seconds=-3600,
    )
    with pytest.raises(JwtVerificationError):
        _build_verifier(issuer_dir).verify(signer.mint())


def test_disallowed_alg(issuer_dir, trusted_keypair):
    import jwt as pyjwt

    payload = {
        "iss": "orchestrator-test",
        "sub": "orchestrator-test",
        "aud": AUDIENCE,
        "iat": int(time.time()),
        "exp": int(time.time()) + 60,
        "jti": "abc",
    }
    # HS256 with a guessed shared secret - server must reject the alg outright.
    token = pyjwt.encode(payload, "guessed-secret", algorithm="HS256")
    with pytest.raises(JwtVerificationError, match="alg"):
        _build_verifier(issuer_dir).verify(token)

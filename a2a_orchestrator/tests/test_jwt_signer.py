"""Smoke tests for the orchestrator-side JWT signer."""

from __future__ import annotations

import time

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from orchestrator.auth import JwtBearerAuth, JwtSigner


def _key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def test_signed_jwt_has_required_claims():
    private_key = _key()
    signer = JwtSigner(
        private_key=private_key,
        algorithm="RS256",
        issuer="orchestrator",
        subject="orchestrator",
        audience="https://kb.example.com",
        lifetime_seconds=300,
        scopes=("a", "b"),
    )
    token = signer.mint()
    decoded = jwt.decode(
        token,
        private_key.public_key(),
        algorithms=["RS256"],
        audience="https://kb.example.com",
    )
    assert decoded["iss"] == "orchestrator"
    assert decoded["sub"] == "orchestrator"
    assert decoded["aud"] == "https://kb.example.com"
    assert decoded["scope"] == "a b"
    assert "jti" in decoded
    assert decoded["exp"] - decoded["iat"] == 300
    assert decoded["iat"] <= int(time.time())


def test_each_call_mints_unique_jti():
    private_key = _key()
    signer = JwtSigner(
        private_key=private_key,
        algorithm="RS256",
        issuer="o",
        audience="a",
        lifetime_seconds=60,
    )
    token_a = signer.mint()
    token_b = signer.mint()
    a = jwt.decode(token_a, private_key.public_key(), algorithms=["RS256"], audience="a")
    b = jwt.decode(token_b, private_key.public_key(), algorithms=["RS256"], audience="a")
    assert a["jti"] != b["jti"]


def test_httpx_auth_attaches_authorization_header():
    private_key = _key()
    signer = JwtSigner(
        private_key=private_key,
        algorithm="RS256",
        issuer="o",
        audience="a",
        lifetime_seconds=60,
    )
    auth = JwtBearerAuth(signer)
    request = httpx.Request("POST", "https://kb.example.com/")
    flow = auth.auth_flow(request)
    next(flow)
    assert request.headers["authorization"].startswith("Bearer ")
    decoded = jwt.decode(
        request.headers["authorization"].split()[1],
        private_key.public_key(),
        algorithms=["RS256"],
        audience="a",
    )
    assert decoded["iss"] == "o"

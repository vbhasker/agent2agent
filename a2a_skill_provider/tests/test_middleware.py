"""End-to-end tests against the assembled Starlette app."""

from __future__ import annotations

from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient

from orchestrator.auth import JwtSigner
from skill_provider.server import build_app
from skill_provider.settings import Settings


@pytest.fixture
def setup(tmp_path: Path):
    issuer_dir = tmp_path / "trusted"
    issuer_dir.mkdir()

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    (issuer_dir / "orchestrator-test.pub").write_bytes(public_pem)

    settings = Settings(
        public_base_url="http://localhost:9001",
        auth_audience="http://localhost:9001",
        auth_issuers_dir=issuer_dir,
        google_api_key="dummy",
    )
    app = build_app(settings)
    signer = JwtSigner(
        private_key=private_key,
        algorithm="RS256",
        issuer="orchestrator-test",
        audience="http://localhost:9001",
        lifetime_seconds=120,
    )
    return app, signer


def test_healthz_is_public(setup):
    app, _ = setup
    with TestClient(app) as client:
        r = client.get("/healthz")
        assert r.status_code == 200


def test_agent_card_is_public(setup):
    app, _ = setup
    with TestClient(app) as client:
        r = client.get("/.well-known/agent-card.json")
        assert r.status_code == 200
        body = r.json()
        assert body["name"] == "Knowledge Assistant"
        assert "agent_jwt" in body["securitySchemes"]


def test_rpc_requires_auth(setup):
    app, _ = setup
    with TestClient(app) as client:
        r = client.post(
            "/",
            json={"jsonrpc": "2.0", "id": "1", "method": "message/send", "params": {}},
        )
        assert r.status_code == 401
        assert r.json()["error"] == "unauthorized"


def test_rpc_accepts_valid_jwt(setup):
    app, signer = setup
    with TestClient(app) as client:
        token = signer.mint()
        r = client.post(
            "/",
            json={"jsonrpc": "2.0", "id": "1", "method": "tasks/list", "params": {}},
            headers={"Authorization": f"Bearer {token}"},
        )
        # Auth passed - any non-401 response means the middleware let us through.
        assert r.status_code != 401, r.text


def test_rpc_rejects_replayed_jwt(setup):
    app, signer = setup
    token = signer.mint()
    with TestClient(app) as client:
        r1 = client.post(
            "/",
            json={"jsonrpc": "2.0", "id": "1", "method": "tasks/list", "params": {}},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r1.status_code != 401
        r2 = client.post(
            "/",
            json={"jsonrpc": "2.0", "id": "2", "method": "tasks/list", "params": {}},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r2.status_code == 401

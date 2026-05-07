"""Build the Starlette app: ADK-on-A2A + JWT auth + healthcheck."""

from __future__ import annotations

import logging

from google.adk.a2a.utils.agent_to_a2a import to_a2a
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .agent import build_agent
from .auth import (
    JwtBearerMiddleware,
    JwtVerifier,
    ReplayCache,
    TrustedIssuerStore,
)
from .card import build_agent_card
from .settings import Settings

logger = logging.getLogger(__name__)


async def _healthz(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def build_app(settings: Settings) -> Starlette:
    """Construct the fully-wired Starlette app."""
    agent = build_agent(settings)
    agent_card = build_agent_card(settings)

    # Parse host/port out of the public URL so the AgentCard URL the framework
    # bakes into the JSON-RPC service descriptor matches what we publish.
    from urllib.parse import urlparse

    parsed = urlparse(settings.public_base_url)
    host = parsed.hostname or settings.host
    port = parsed.port or settings.port
    protocol = parsed.scheme or ("https" if settings.tls_enabled else "http")

    app: Starlette = to_a2a(
        agent,
        host=host,
        port=port,
        protocol=protocol,
        agent_card=agent_card,
    )

    # Auth wiring.
    issuer_store = TrustedIssuerStore(settings.auth_issuers_dir)
    if not issuer_store.issuers():
        logger.warning(
            "no trusted issuers loaded from %s - all authenticated requests will be "
            "rejected. Drop public-key PEM files into that directory and restart.",
            settings.auth_issuers_dir,
        )
    replay_cache = ReplayCache(ttl_seconds=settings.auth_replay_cache_ttl_seconds)
    verifier = JwtVerifier(
        issuer_store=issuer_store,
        audience=settings.auth_audience,
        replay_cache=replay_cache,
        clock_skew_seconds=settings.auth_clock_skew_seconds,
        max_token_lifetime_seconds=settings.auth_max_token_lifetime_seconds,
    )
    app.add_middleware(JwtBearerMiddleware, verifier=verifier)

    # Health route is added last so the middleware sees it as a public path.
    app.router.routes.insert(0, Route("/healthz", _healthz, methods=["GET"]))

    # Stash for tests / introspection.
    app.state.settings = settings
    app.state.agent_card = agent_card
    app.state.jwt_verifier = verifier
    return app

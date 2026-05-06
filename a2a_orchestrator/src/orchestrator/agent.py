"""Orchestrator ADK agent that delegates to the remote A2A skill provider."""

from __future__ import annotations

import logging
import ssl
from typing import Any

import httpx
from google.adk.agents import LlmAgent
from google.adk.agents.remote_a2a_agent import (
    AGENT_CARD_WELL_KNOWN_PATH,
    RemoteA2aAgent,
)

from .auth import JwtBearerAuth, JwtSigner, load_private_key
from .settings import Settings

logger = logging.getLogger(__name__)


ORCHESTRATOR_INSTRUCTION = """\
You are the Orchestrator. You coordinate work across remote A2A agents.

Currently you have access to one remote agent:
  * ``knowledge_assistant`` - summarizes passages and answers grounded
    questions.

Routing rules:
* For any request that involves summarizing a passage or answering a question
  about supplied text, delegate to ``knowledge_assistant`` via the
  ``transfer_to_agent`` mechanism.
* If the user asks something completely outside that capability, answer
  yourself - briefly and honestly say you don't have a specialized tool for it.
* Do not fabricate tool calls. If a delegation fails with an auth or
  connectivity error, surface the failure clearly to the user; do not retry
  silently more than once.
"""


def build_httpx_client(settings: Settings) -> httpx.AsyncClient:
    """An httpx.AsyncClient wired with JWT bearer auth and (optional) mTLS."""
    private_key = load_private_key(
        settings.private_key_file, settings.private_key_passphrase
    )
    signer = JwtSigner(
        private_key=private_key,
        algorithm=settings.jwt_algorithm,
        issuer=settings.client_id,
        subject=settings.client_id,
        audience=settings.skill_provider_audience,
        lifetime_seconds=settings.jwt_lifetime_seconds,
        scopes=settings.jwt_scopes,
        key_id=settings.client_id,
    )
    auth = JwtBearerAuth(signer)

    verify: bool | ssl.SSLContext = settings.tls_verify
    if settings.tls_ca_bundle_file is not None:
        ctx = ssl.create_default_context(cafile=str(settings.tls_ca_bundle_file))
        if settings.mtls_enabled:
            ctx.load_cert_chain(
                certfile=str(settings.tls_client_cert_file),
                keyfile=str(settings.tls_client_key_file),
            )
        verify = ctx
    elif settings.mtls_enabled:
        ctx = ssl.create_default_context()
        ctx.load_cert_chain(
            certfile=str(settings.tls_client_cert_file),
            keyfile=str(settings.tls_client_key_file),
        )
        verify = ctx

    timeout = httpx.Timeout(settings.request_timeout_seconds)
    return httpx.AsyncClient(auth=auth, verify=verify, timeout=timeout)


def build_remote_skill_provider(
    settings: Settings, httpx_client: httpx.AsyncClient
) -> RemoteA2aAgent:
    """Construct the RemoteA2aAgent that points at the skill provider.

    We pass the agent-card URL (well-known path); ADK will resolve it through
    our authenticated httpx client (so even card discovery is signed - belt
    and suspenders, the card itself is also publicly served).
    """
    card_url = settings.skill_provider_url.rstrip("/") + AGENT_CARD_WELL_KNOWN_PATH
    return RemoteA2aAgent(
        name="knowledge_assistant",
        description=(
            "Remote A2A skill provider exposing summarization and grounded Q&A."
        ),
        agent_card=card_url,
        httpx_client=httpx_client,
        timeout=settings.request_timeout_seconds,
    )


def build_agent(settings: Settings) -> tuple[LlmAgent, httpx.AsyncClient]:
    """Build the orchestrator ADK agent.

    Returns the agent and the httpx client so the caller can ``await
    httpx_client.aclose()`` on shutdown.
    """
    httpx_client = build_httpx_client(settings)
    skill_provider = build_remote_skill_provider(settings, httpx_client)

    orchestrator = LlmAgent(
        model=settings.model,
        name="orchestrator",
        description="Workflow orchestrator that delegates to remote A2A agents.",
        instruction=ORCHESTRATOR_INSTRUCTION,
        sub_agents=[skill_provider],
    )
    return orchestrator, httpx_client


async def discover_agent_card(settings: Settings) -> dict[str, Any]:
    """Fetch and return the skill provider's agent card. Useful for debugging."""
    async with build_httpx_client(settings) as client:
        url = settings.skill_provider_url.rstrip("/") + AGENT_CARD_WELL_KNOWN_PATH
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.json()

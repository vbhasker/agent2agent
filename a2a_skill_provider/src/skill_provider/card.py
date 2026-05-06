"""AgentCard construction with A2A 0.3 security schemes.

The card declares a single security scheme - JWT bearer (private_key_jwt-style
client assertion). Any A2A 0.3-conformant client that resolves this card knows
to mint a signed JWT and pass it as ``Authorization: Bearer <jwt>``.
"""

from __future__ import annotations

from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentSkill,
    HTTPAuthSecurityScheme,
    SecurityScheme,
)

from .settings import Settings

JWT_SCHEME_NAME = "agent_jwt"


def build_agent_card(settings: Settings) -> AgentCard:
    skills = [
        AgentSkill(
            id="summarize_text",
            name="Summarize Text",
            description=(
                "Extract the most important sentences from a passage. Accepts "
                "a free-text passage and an optional max-sentence count."
            ),
            tags=["summarization", "nlp", "knowledge"],
            examples=[
                "Summarize this article in 3 sentences: ...",
                "Give me a 1-sentence TL;DR of: ...",
            ],
            input_modes=["text"],
            output_modes=["text"],
        ),
        AgentSkill(
            id="answer_question",
            name="Answer Question",
            description=(
                "Answer a natural-language question, optionally grounded in "
                "supplied context. Prefers context over prior knowledge."
            ),
            tags=["qa", "knowledge", "grounded"],
            examples=[
                "What does this contract say about termination?",
                "Given the following passage, answer: ...",
            ],
            input_modes=["text"],
            output_modes=["text"],
        ),
    ]

    jwt_scheme = SecurityScheme(
        root=HTTPAuthSecurityScheme(
            type="http",
            scheme="bearer",
            bearer_format="JWT",
            description=(
                "Server-to-server authentication via signed JWT (private_key_jwt). "
                "Clients sign a short-lived (<=5 min) JWT with their private key. "
                "The token must include claims iss, sub, aud, iat, exp, jti and "
                "be signed with RS256/RS384/RS512/ES256/ES384. The server "
                "verifies signatures against a registry of trusted issuer "
                f"public keys, and enforces aud == '{settings.auth_audience}'."
            ),
        )
    )

    return AgentCard(
        protocol_version="0.3.0",
        name="Knowledge Assistant",
        description=(
            "A2A skill provider exposing summarization and grounded Q&A. "
            "Authenticated via signed JWT bearer (private_key_jwt)."
        ),
        version="0.1.0",
        url=settings.public_base_url,
        preferred_transport="JSONRPC",
        default_input_modes=["text"],
        default_output_modes=["text"],
        capabilities=AgentCapabilities(streaming=True, push_notifications=False),
        skills=skills,
        security_schemes={JWT_SCHEME_NAME: jwt_scheme},
        security=[{JWT_SCHEME_NAME: []}],
        supports_authenticated_extended_card=False,
    )

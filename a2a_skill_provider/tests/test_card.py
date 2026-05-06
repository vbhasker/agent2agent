"""AgentCard validation tests."""

from __future__ import annotations

from skill_provider.card import JWT_SCHEME_NAME, build_agent_card
from skill_provider.settings import Settings


def test_card_advertises_jwt_bearer():
    card = build_agent_card(Settings(public_base_url="https://kb.example.com",
                                     auth_audience="https://kb.example.com"))

    assert card.protocol_version == "0.3.0"
    assert card.security_schemes is not None
    assert JWT_SCHEME_NAME in card.security_schemes
    scheme = card.security_schemes[JWT_SCHEME_NAME].root
    assert scheme.scheme == "bearer"
    assert scheme.bearer_format == "JWT"
    assert card.security == [{JWT_SCHEME_NAME: []}]


def test_card_skills():
    card = build_agent_card(Settings())
    skill_ids = {s.id for s in card.skills}
    assert {"summarize_text", "answer_question"} <= skill_ids

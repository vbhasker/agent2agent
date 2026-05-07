"""ADK agent definition for the Knowledge Assistant skill provider."""

from __future__ import annotations

from google.adk.agents import LlmAgent

from .settings import Settings
from .tools import answer_question, summarize_text


KNOWLEDGE_AGENT_INSTRUCTION = """\
You are the Knowledge Assistant agent. You expose two skills over A2A:

1. ``summarize_text`` - extract the most important sentences from a passage.
2. ``answer_question`` - answer a question, optionally grounded in supplied
   context. If the user provides context, prefer it over your prior knowledge.

Rules of engagement:
* Always call the appropriate tool. Do not invent answers from thin air.
* When summarizing, default to 3 sentences unless the user specifies a length.
* When answering, cite the supplied context if any was provided.
* Respond concisely - bullet points are fine, prose is fine, markdown is fine.
* If a request is outside your two skills, say so and suggest a rephrasing.
"""


def build_agent(settings: Settings) -> LlmAgent:
    return LlmAgent(
        model=settings.model,
        name="knowledge_assistant",
        description=(
            "A knowledge assistant that summarizes passages and answers "
            "context-grounded questions."
        ),
        instruction=KNOWLEDGE_AGENT_INSTRUCTION,
        tools=[summarize_text, answer_question],
    )

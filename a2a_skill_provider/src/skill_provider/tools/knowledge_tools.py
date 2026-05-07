"""Tools backing the Knowledge Assistant skills.

These tools are intentionally self-contained (no external services) so the
example is reproducible. Replace the bodies with calls to your real
knowledge / search / RAG stack.
"""

from __future__ import annotations

import re
from typing import Any


def summarize_text(text: str, max_sentences: int = 3) -> dict[str, Any]:
    """Produce an extractive summary of ``text``.

    Args:
        text: The passage to summarize.
        max_sentences: Maximum number of sentences in the summary.

    Returns:
        A dict with ``summary`` (string) and ``sentence_count`` (int).
    """
    if not text or not text.strip():
        return {"summary": "", "sentence_count": 0}
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    chosen = sentences[: max(1, max_sentences)]
    return {"summary": " ".join(chosen), "sentence_count": len(chosen)}


def answer_question(question: str, context: str | None = None) -> dict[str, Any]:
    """Answer a question, optionally grounded in supplied ``context``.

    The body is intentionally a thin shim - the LLM driving the ADK agent
    does the real reasoning. This tool only structures the output and
    advertises the capability through the tool registry / agent card.

    Args:
        question: The user's question.
        context: Optional context the LLM should ground the answer in.

    Returns:
        A dict with ``question``, ``context_provided`` and ``status``.
    """
    return {
        "question": question.strip(),
        "context_provided": bool(context and context.strip()),
        "status": "ready",
    }

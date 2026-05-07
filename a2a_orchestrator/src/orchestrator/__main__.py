"""Orchestrator CLI entrypoint.

Subcommands:
    discover     Fetch and print the skill-provider's AgentCard.
    chat         Run an interactive REPL against the orchestrator agent.
    invoke       Send a single prompt and print the response.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import uuid

from google.adk.runners import InMemoryRunner
from google.genai import types as genai_types

from .agent import build_agent, discover_agent_card
from .logging_config import configure_logging
from .settings import get_settings

logger = logging.getLogger(__name__)


async def _run_query(query: str, *, session_id: str | None = None) -> str:
    settings = get_settings()
    agent, httpx_client = build_agent(settings)
    runner = InMemoryRunner(agent=agent, app_name="orchestrator")
    user_id = "cli"
    sid = session_id or uuid.uuid4().hex
    try:
        await runner.session_service.create_session(
            app_name="orchestrator", user_id=user_id, session_id=sid
        )
    except Exception:
        pass  # session may already exist when reused

    output: list[str] = []
    try:
        async for event in runner.run_async(
            user_id=user_id,
            session_id=sid,
            new_message=genai_types.Content(
                role="user", parts=[genai_types.Part.from_text(text=query)]
            ),
        ):
            if event.is_final_response() and event.content and event.content.parts:
                for part in event.content.parts:
                    if part.text:
                        output.append(part.text)
    finally:
        await httpx_client.aclose()
    return "\n".join(output).strip()


async def _chat() -> None:
    settings = get_settings()
    agent, httpx_client = build_agent(settings)
    runner = InMemoryRunner(agent=agent, app_name="orchestrator")
    user_id = "cli"
    session_id = uuid.uuid4().hex
    await runner.session_service.create_session(
        app_name="orchestrator", user_id=user_id, session_id=session_id
    )
    print(f"Connected to {settings.skill_provider_url} as '{settings.client_id}'.")
    print("Type your message. Ctrl-D or 'exit' to quit.")
    try:
        while True:
            try:
                line = input("you> ").strip()
            except EOFError:
                print()
                break
            if not line:
                continue
            if line in {"exit", "quit"}:
                break
            async for event in runner.run_async(
                user_id=user_id,
                session_id=session_id,
                new_message=genai_types.Content(
                    role="user", parts=[genai_types.Part.from_text(text=line)]
                ),
            ):
                if (
                    event.is_final_response()
                    and event.content
                    and event.content.parts
                ):
                    text = "\n".join(p.text for p in event.content.parts if p.text)
                    if text:
                        print(f"agent> {text}")
    finally:
        await httpx_client.aclose()


async def _discover() -> None:
    settings = get_settings()
    card = await discover_agent_card(settings)
    print(json.dumps(card, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(prog="a2a-orchestrator")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("discover", help="Fetch and print the skill-provider's AgentCard.")
    sub.add_parser("chat", help="Interactive chat with the orchestrator agent.")
    invoke = sub.add_parser("invoke", help="Send a single prompt and exit.")
    invoke.add_argument("prompt", help="The prompt to send.")

    args = parser.parse_args()
    settings = get_settings()
    configure_logging(settings.log_level)

    if args.cmd == "discover":
        asyncio.run(_discover())
    elif args.cmd == "invoke":
        result = asyncio.run(_run_query(args.prompt))
        print(result)
    elif args.cmd == "chat":
        try:
            asyncio.run(_chat())
        except KeyboardInterrupt:
            sys.exit(0)


if __name__ == "__main__":
    main()

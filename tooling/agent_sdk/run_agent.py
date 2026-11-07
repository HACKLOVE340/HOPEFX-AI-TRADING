"""Personal developer tool: run a Claude Agent SDK agent against this repo.

NOT part of the HOPEFX runtime. Nothing in app.py, core/, api/ or ai/ imports
this file, and the Docker build excludes tooling/. See README.md.

Every file write, edit, and shell command (including git) is put to you for
approval on the terminal. Read-only tools (Read, Glob, Grep) run unprompted.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
READ_ONLY_TOOLS = frozenset({"Read", "Glob", "Grep"})


def _require_api_key() -> None:
    # The owner supplies the key. There is no default and no placeholder.
    key = os.environ.get("AGENT_SDK_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        sys.exit("Set AGENT_SDK_API_KEY (or ANTHROPIC_API_KEY) in your shell. Refusing to start.")
    os.environ["ANTHROPIC_API_KEY"] = key


async def _ask_before_acting(tool_name, tool_input, _context):
    sdk = importlib.import_module("claude_agent_sdk")
    PermissionResultAllow, PermissionResultDeny = sdk.PermissionResultAllow, sdk.PermissionResultDeny

    if tool_name in READ_ONLY_TOOLS:
        return PermissionResultAllow()
    print(f"\n--- agent wants to run {tool_name} ---\n{tool_input}")
    answer = await asyncio.to_thread(input, "Allow? [y/N] ")
    if answer.strip().lower() == "y":
        return PermissionResultAllow()
    return PermissionResultDeny(message="Denied by the operator.")


async def main(prompt: str) -> None:
    _require_api_key()
    sdk = importlib.import_module("claude_agent_sdk")
    AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, TextBlock = (
        sdk.AssistantMessage,
        sdk.ClaudeAgentOptions,
        sdk.ClaudeSDKClient,
        sdk.TextBlock,
    )

    options = ClaudeAgentOptions(
        cwd=str(REPO_ROOT),
        permission_mode="default",  # never bypassPermissions / acceptEdits
        allowed_tools=sorted(READ_ONLY_TOOLS),
        can_use_tool=_ask_before_acting,
        setting_sources=["project"],  # load this repo's CLAUDE.md and skills
    )
    async with ClaudeSDKClient(options=options) as client:
        await client.query(prompt)
        async for message in client.receive_response():
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        print(block.text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("prompt", help="The task for the agent.")
    asyncio.run(main(parser.parse_args().prompt))

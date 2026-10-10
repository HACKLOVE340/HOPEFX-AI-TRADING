# tooling/agent_sdk — personal developer tool

**This is not part of HOPEFX.** It is a local tool for the repository owner to
run a Claude Agent SDK agent that works on this repository the way a Claude Code
session does. The running app never imports it, no router or AI Hub page reaches
it, and `.dockerignore` keeps `tooling/` out of every image.

> **Warning.** The agent has the same capabilities as a human developer with
> repo access: it can edit files, run tests, and run git. Review every diff it
> produces before you merge it.

## Prerequisites

- Python 3.11+ and `pip install claude-agent-sdk` (install it in your own
  environment; it is deliberately not in `requirements.txt`). The SDK drives the
  Claude Code CLI, so Node.js 18+ must be installed as well.
- A key you supply yourself, exported in your shell:
  `export AGENT_SDK_API_KEY=...`. Never commit it and never put it in `.env`
  files that ship. For a local Ollama or other Anthropic-compatible endpoint,
  also export `ANTHROPIC_BASE_URL` to point at it.

## Run

```bash
python tooling/agent_sdk/run_agent.py "Run ruff on risk/ and explain any findings"
```

The working directory is set to the repository root, and the repo's
`CLAUDE.md` is loaded. Read-only tools run unprompted; **every write, edit and
shell/git command asks `Allow? [y/N]`** and defaults to no. Do not switch it to
`bypassPermissions` or `acceptEdits`.

In your own CI, pass the key as a secret and keep the prompt-on-write callback,
or run it read-only by denying everything outside `Read`/`Glob`/`Grep`.

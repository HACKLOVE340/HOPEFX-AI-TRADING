# Handover snapshot, 2026-11 consolidation

> **Start with [HANDOFF_2026-11-27.md](HANDOFF_2026-11-27.md)**: current state, order of work, owner-only actions.

Written 2026-11-26 while landing the 2026-11 consolidation onto `claude/brave-hamilton-f9ih9s`. These files
existed only in an ephemeral session scratchpad and are kept here so they do not depend on one session.
Each is a **snapshot**: figures are as of the date in the file and may be stale. The scripts and registers
(`python scripts/backlog_report.py`, `docs/audit/CORRECTION_REGISTER.md`, `docs/REGISTRY.toml`) are the
source of truth. Owner decisions are recorded in `docs/ai/OWNER_DIRECTIVES.md` (directives 24-27 were
added 2026-11-26). Contents are unchanged except a short header prepended to each.

| File | Purpose | Disposition |
|---|---|---|
| `OWNER_DECISIONS_2026-11-12.md` | Owner answers picked from question popups, 2026-11-12 | Kept as snapshot; the standing decisions are in `docs/ai/OWNER_DIRECTIVES.md` |
| `HOPEFX_MASTER_PLAN.md` | One to-do list: original programme plus audit findings, measured 2026-11-11 | Kept as snapshot; supersedes `HOPEFX_PLAN.md`; measured state is `scripts/backlog_report.py` |
| `HOPEFX_PLAN.md` | Earlier to-do plan built from the 12 uploaded audit files | Superseded by `HOPEFX_MASTER_PLAN.md`; kept for history |
| `BACKLOG_NOTES.md` | Owner backlog notes recorded during the presence work, not started | Kept as snapshot |
| `VERIFIED_CLAIMS.md` | Audit claims re-checked against main and the brave-hamilton branch | Kept as snapshot; open items live in `docs/audit/CORRECTION_REGISTER.md` |
| `INVENTORY.md` | Read-only inventory of branch and PR heads against main | Kept as snapshot; the disposition that acted on it is `docs/audit/evidence/consolidation_disposition_2026-11-26.md` |
| `COPY_AUDIT.md` | Hard-coded marketing copy candidates (line refs on an older worktree) | Kept as snapshot; line numbers will have moved |
| `PRESENCE_SUMMON_DESIGN.md` | Design research for AI presence Summon and Operate (not approved) | Kept as snapshot; needs a `flow-prototype` approval before any UI |
| `PLUGIN_3D_SURVEY.md` | Survey of plugins, MCP servers and skills for a 3D presence | Kept as snapshot; many entries UNVERIFIED |
| `KAWAII_PHYSICS_REPORT.md` | Research report on the KawaiiPhysics project (licence, versions) | Kept as snapshot; read-only research, no code run |
| `create_archive_tags.sh` | Script to create archive tags for unmerged work from the owner's own clone | Kept for reference; header comment only added; **not run** by the landing |

## Part 1 outcome: the watchlist fix

Fix from `/tmp/wt-merge-prep` (`api/watchlist.py` plus
`tests/unit/test_the_first_watchlist_add_keeps_the_symbols_on_screen.py`): **APPLIED, not superseded.**
Run against the tip `f6927a2de`, the test failed 2 of 3
(`test_the_first_add_keeps_the_defaults_and_appends`,
`test_adding_a_symbol_already_on_the_default_board_says_so`), so the tip had no equivalent behaviour. With
the fix applied, all pass, as do the other four `*watchlist*` unit tests. Committed as its own commit.

## Skipped

Nothing was skipped: all eleven files scanned clean with `detect-secrets` and none exceeds 500 KB
(largest is `PRESENCE_SUMMON_DESIGN.md`, about 60 KB).

## Owner question: the plugin agents (answered 2026-11-27)

**Question.** Where do the ~262 agents and ~3,395 skills counted in the presence prototype's roster come from, and
does HOPEFX need them?

**Answer, measured on branch `claude/brave-hamilton-f9ih9s` on 2026-11-27.** They are Claude Code marketplace plugins
loaded in the assistant's own tooling session, not part of the HOPEFX repository or runtime. Nothing in the repository
needs them installed to run.

| Fact | Command | Result |
|---|---|---|
| What `.claude/` holds in the repo | `git ls-files .claude \| awk -F/ '{print $2}' \| sort \| uniq -c` | `hooks` (1 file, `session-start.sh`), `settings.json` (1), `skills` (308 files) |
| Skills | `ls .claude/skills` minus `licenses/`, `_vendor/`, `README.md` | 71 skill directories |
| No agent definitions | `git ls-files .claude/agents \| wc -l` | 0 |
| No plugin definitions | `git ls-files \| grep -iE "plugin\.json\|marketplace\.json\|\.claude-plugin"` | no output |
| No enabled plugins setting | `git grep -n enabledPlugins -- .claude ':!*.md'` | no output |
| The roster is prototype data | `docs/ai/prototypes/presence-world/source/proto/roster/roster.json` | a list of 262 entries (copied from plugin text, licence UNVERIFIED, REMAINING F-7) |
| HOPEFX's own agents | `ai/agent/registry.py::get_agent_registry()` (empty by default); `app.py` (line ~609) calls `ai/agent/specs/chat.py::ensure_chat_agent` at startup | one registered agent: the chat orchestrator `hopefx.assistant.chat` |

So the plugin agents cannot be "real residents" of the presence world: they have no HOPEFX runtime. Under directive
50 they stay hidden, not mocked. Real HOPEFX agents are built through the registry (directive 54; NEXT_DISPATCH job
11).

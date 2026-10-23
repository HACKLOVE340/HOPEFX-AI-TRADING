# Pinned references: gap map against HOPEFX

**Date:** 23 October 2026. **Method:** every pinned reference in `REFERENCE_REPOSITORIES_2026-10-18.md` was downloaded from `codeload.github.com` at its pinned commit and read. Licences were read from each repository's own LICENSE file, not from GitHub's label. Every HOPEFX status below comes from a `grep` or file read recorded in this session. A keyword hit alone was never counted as a capability.

**Licence rule:** patterns only for FSL, GPL, and LGPL references. No code is copied from any reference. MIT, Apache-2.0, and OpenBB (Apache-2.0) may be reused with attribution, and each reuse is recorded here.

## Register

| Reference | Pin (short) | Licence (from LICENSE file) | What it offers HOPEFX | HOPEFX today (measured) | Gap | Decision needed |
|---|---|---|---|---|---|---|
| **APEX-UI** | `a8732fad` | MIT | Reasoning-web layout: central node, agents on a ring, consulted agents lit | `ai/council/` and `CouncilPanel.tsx` built this session, re-implemented | Closed for the council. The presence picture is separate (see below). | None |
| **BOPS** | `62c7f98d` | FSL-1.1-ALv2 | Team of bots, channels, approval tiers | Parity register `AI_CORE_BOPS_PARITY_2026-10-23.md` | Phone calls, inbound text and email, Slack/Telegram/Discord commands, app connectors missing. Outbound-only messaging exists. | Vendor choices (telephony, mail, connectors). Patterns only. |
| **OpenTerminal** | `aed097c6` | MIT | Widget workspace (`react-grid-layout`), saved layout, command palette, per-widget error boundary, value flash | Command palette: present (`CommandPalette.tsx`). Flash: present (`LivePriceTicker.tsx`). Error boundaries: 14 files. **Widget workspace: 0 files.** | Missing: a resizable, saved widget grid for the AI Core. Licence is MIT, so attribution is required. | Approve adding the `react-grid-layout` dependency. |
| **OpenBB** | `cbf37e1f` | Apache-2.0 (LICENSE file says so; GitHub showed NOASSERTION) | Agent and MCP tooling over a data platform | **MCP: 0 matches** in `ai/`, `api/`, `core/`. Spec §7 lists MCP as development-only skills. | Missing: an MCP server that exposes the **read-only** tool bus. Money-path actions must stay out of it. | Decide which tools (read-only only, for now) are exposed. |
| **REA** | `093ce695` | MIT | Evidence-driven verification, reverse-engineering with agents | HOPEFX has evidence locators on capability rows (`ai/hub/capabilities.py`) and a verifier. | Partial: no runtime evidence chain for AI explanations. | Decide whether explanations must cite evidence rows. |
| **ManimGX** | `cfd33af5` | MIT (LICENSE file read) | Animated explanation artefacts | 0 matches for `manim` in the repository. | Missing. Optional. Would render explanation video from evidence. | Low priority. |
| **Hummingbot** | `9af100d6` | Apache-2.0 | Connector abstraction and kill-switch pattern | Kill switch present in `risk/circuit_breakers.py` and the lockdown work. Broker adapters in `brokers/`. | Largely covered. The register warns order-capable code must stay behind risk and the kill switch, and it does. | None new. |
| **Freqtrade** | `23eeadc8` | GPL-3.0 (patterns only) | Protections: StoplossGuard, MaxDrawdown, CooldownPeriod, LowProfitPairs | Max drawdown (12 files), cooldown (5 files), consecutive-loss trip (`circuit_breakers.py`, default 5). **StoplossGuard: 0. LowProfitPairs: 0.** | Partial. The consecutive-loss trip has no time window. A time-windowed guard would change live trade refusals. | **Owner decision**: enable a time-windowed loss guard, and its window and count. Not built without that decision. |
| **LEAN** | `d4cac375` | Apache-2.0 | Risk models: per-security and portfolio drawdown, sector exposure, trailing stop, unrealised-profit cap | Trailing stop (2 files). Drawdown (12 files). **Sector exposure: 0. Unrealised-profit cap per security: 0.** | Partial. Sector exposure matters only for a multi-symbol book. | Decide whether HOPEFX will trade multiple symbols at once. |
| **Nautilus Trader** | `68752612` | LGPL-3.0 (patterns only) | Deterministic event-driven engine, same code for backtest and live | Event bus (`ai/bus/`), backtest runner. Not the same code path for both. | Partial. Patterns only. | Decide whether to unify the backtest and live paths. |
| **vn.py** | `c6e231ca` | MIT | Gateway abstraction over brokers | `brokers/base.py` and adapters. | Covered by the adapter layer. | None |
| **NVIDIA Model-Optimizer** | `d7cbff34` | Apache-2.0 (licence file in `.claude/skills/licenses/`, read) | Model optimisation skills | Installed as adapted skills (`.claude/skills/modelopt-*`), per the register. | Covered. | None |

## Colour: the reference picture against the theme

Sampling the AI Hub reference picture (`frontend/public/hub/ai-core-presence.webp`) gives blue-indigo glow at hue 220–240, with silver-blue highlights (for example `#8f97bf`, `#5f7fbf`). The global theme's `--holo` is gold (`#c9a96a`). The trading dashboard reference (`/tmp/arena-coding-uploads/image-1.png`) is gold on navy.

Decision taken: the **presence scene** uses the picture's own blue-indigo palette, scoped to `.ppic`. The **global gold theme** is unchanged, because the trading pages match the dashboard reference. The owner should confirm this split: AI pages in blue-indigo, trading pages in gold.

## Platform findings from this survey

- The council's `scan_secrets` reading needs triage before it is trusted.
- Slow council reads need a background refresh.
- The synthesis false-reassurance defect is fixed, with a regression test.

## Build order from this map

1. Widget workspace for the AI Core (OpenTerminal, MIT): needs the dependency decision.
2. Read-only MCP server over the tool bus (OpenBB, Apache-2.0): needs the tool-list decision.
3. Time-windowed loss guard (Freqtrade pattern, re-implemented): needs the owner's parameters.
4. Multi-symbol sector exposure (LEAN pattern, re-implemented): needs the multi-symbol decision.

## Owner decisions (2026-10-23)

- **Build order:** all four builds, one after another: (1) widget workspace, (2) read-only MCP, (3) time-windowed loss guard, (4) sector exposure. Each needs its own verification before the next starts.
- **Loss guard:** 3 stops within 60 minutes, then pause for 60 minutes. Changes live refusals, so it needs its own gate row and injected-defect test before it ships.
- **Phone calls:** AgentPhone chosen as the vendor. Number and monthly cost still to be confirmed by the owner before purchase.
- **Colour:** owner answered "It should follow the theme". This conflicts with the earlier directive (presence in reference blue-indigo, global theme unchanged). **Open: owner to confirm which applies.** Until then the presence stays as committed in `0043ff5`.
- **Widget workspace:** AGENTS.md requires a `flow-prototype` approval before production UI work. Not started until that approval is given.

## Build 3 done: time-windowed loss guard (2026-10-23)

- Live path: `execution/trade_executor.py`. `execution/stoploss_guard.py` is the new rolling-window counter. Defaults: 3 losing closes in 60 minutes, pause entries 60 minutes. Env overrides: `STOPLOSS_GUARD_MAX_LOSSES`, `STOPLOSS_GUARD_WINDOW_MINUTES`, `STOPLOSS_GUARD_PAUSE_MINUTES`.
- Gate row: `stoploss_guard_rolling_window` in `docs/GATE_EVIDENCE.toml`.
- Limit: window is process-local and clears on restart, like the existing streak counter.

**Dead control found while wiring:** `risk/circuit_breakers.CircuitBreaker` (the class that holds the existing consecutive-loss and drawdown trips) is not constructed by any production module. Only tests and its own registry use it. `pre_trade_check` and `update_trade_result` have no production callers. The loss guard was therefore placed on the live executor, not in that class. Wiring or retiring the old class is a separate decision and is not done here.

## Build 2 done: read-only MCP surface (2026-10-23)

- Endpoint: `POST /api/ai-core/mcp` (JSON-RPC 2.0, MCP `initialize`, `ping`, `tools/list`, `tools/call`). Module: `ai/tools/mcp_readonly.py`. Reference: OpenBB's MCP layer (Apache-2.0); no code copied.
- Listed and callable only when a department action is implemented, `READ_ONLY`, approval-free, and enabled. Today that is 49 actions. `place_order`, `cancel_order`, `block_deploy`, `propose_derisk` and `propose_fix` are unimplemented stubs and are not exposed.
- Shadow dry-run actions (`shadow_place_order`, `shadow_cancel_order`) are READ_ONLY and exposed. They send nothing.
- `scan_secrets` is exposed. It returns counts and locations, never values.
- Access: viewer role, the same as the council. Account balance and market charts are therefore readable by viewers through this endpoint, as they are through the existing AI Core reads.
- The only POST on the AI Core router is `/api/ai-core/mcp`. `test_ai_core_surface.py` now allows exactly that route and fails on any other mutating method.
- Gate row: `mcp_readonly_exposure_filter`.

## Build 4 done: sector exposure (2026-10-23)

- Owner decision: group FX pairs by base currency, 40% of equity per group.
- Built: `risk/currency_exposure.py` (pure check) and `PreTradeGate._check_currency_exposure` (gate step after `position_size`). Gate row `currency_exposure_40pct_per_base` in `docs/GATE_EVIDENCE.toml`, with three injected defects.
- Wiring: `execution/trade_executor.py` and `execution/engine.py` pass their position store as `position_source`. The gate normalises the `PositionTracker` and `PositionManager` field names.
- Grouping: only six-letter pairs whose two legs are ISO 4217 fiat currencies are grouped. `XAUUSD` and other metals are not, so they are not limited.
- Fail-closed: unpriced FX entries and unmeasured open positions are refused. A market order takes the tracker's mark only if the same symbol is already open. Otherwise it stays refused.
- **Default taken, owner to confirm:** `max_open_positions` still reads `RiskManager.open_positions`, so it stays inert. Wiring the tracker there too would change live blocking and is not done.
- **Default taken, owner to confirm:** unpriced FX market orders are refused. A market-feed reference price would unblock them and is not built.

## Build 4 decision record: sector exposure (2026-10-23)

- Owner decision: group FX pairs by base currency, 40% of equity per group.
- **Finding:** the position list the pre-trade gate reads (`RiskManager.open_positions`, `risk/manager.py`) is never written by production code. `register_position` has no caller outside tests. The gate therefore sees zero open positions on live trades. Its `max_open_positions` check and any sector check built on that list are inert in production.
- The real position store is `execution/position_tracker.py`.
- Decision needed before building: wire the gate to the position tracker. That makes the sector check real, and it also activates the existing `max_open_positions` check against live data, which can block trades that pass today. This is a live-trading behaviour change, so it waits for the owner.
- Superseded by the build above (2026-10-23). This record is kept for history.

## Approved but not yet built (2026-10-23)

- Widget workspace: built to production (see the section below). The browser pass is still open.
- AgentPhone: owner approved setup. Number and monthly cost still needed before any purchase.
- Colour: owner confirmed presence in blue-indigo and trading pages in gold.

## Widget workspace: approved, production built, prototype absorbed (2026-10-23)

- **Approval:** the owner chose "Approve as-is" on 2026-10-23. The approval covers the prototype's flow, its states, and the `react-grid-layout` dependency.
- **Winner and why:** the single approved prototype (commit `09fb310`). It was the only candidate. It met the owner's constraints: read-only, live, boundary kept, keyboard-first.
- **Production:** `api/ai_core_actions.py` (`GET` and `PUT /api/ai-core/widget-layout`, superadmin only), `ai/core/widget_layout.py` (allowlist, validation, honest default), `frontend/src/components/ai/WidgetWorkspace.tsx`, mounted on the AI Core Overview tab.
- **Deviations from the prototype, stated:** (1) The catalogue keeps all eight widgets. Three have no live source yet and say so ("unknown, not zero"). (2) Sizes are saved with the order, so a resize survives reload. The prototype saved order only. (3) The viewer role is enforced by the server (403) and by the UI. The AI Core page is superadmin-only (`docs/ai/AI_HUB_DECISIONS.md` D5), so a viewer cannot reach it today.
- **Not verified, open:** a real browser pass. No browser is installed in the sandbox, and browser downloads are outside the allowed hosts. Live-region timing, focus restoration after the dialog, and reduced-motion appearance are checked only in jsdom (16 widget tests). They need a browser pass before release.
- **Prototype removed:** `docs/design/ai-core-widget-workspace-flow-prototype.html` was throwaway. It is absorbed into production, as the flow-prototype skill requires.

## Widget workspace: prototype record (2026-10-23, historical)

- File (removed): `docs/design/ai-core-widget-workspace-flow-prototype.html`. One standalone HTML file, no dependency, no network, read-only. It is the fallback runtime under the flow-prototype skill.
- Reference: OpenTerminal (MIT) for the widget grid, command palette and per-widget error isolation. Pattern only; no code is copied yet.
- Covered states: ready, loading skeleton, empty, offline with retry, save failure with retry or cancel, session expiry, viewer role (save and reset disabled with reason), add with duplicate and five-widget limit, keyboard move and resize, remove with inline confirm, reset with confirm, mobile bottom sheet.
- Verified: 30 pathway checks run under jsdom in a scratch directory outside the repository (`ALL PASS`). Two bugs were found and fixed while building it: a stale scenario state on dropdown change, and unreachable duplicate and limit states.
- Not verified: real browser rendering, live-region announcement timing, focus restoration after dialogs, and reduced-motion appearance. Those need a browser pass before approval.
- Production code is unchanged. Nothing may be built into production until the owner approves this prototype, as AGENTS.md requires.

## Defensive intelligence workspace: status (2026-10-23)

- **Governed writes, existing and verified:** review-task creation, decision recording (accepted, deferred, rejected, each written to the decision ledger), and the approved job console (submit with an `approval_ref`). They live in `api/ai_core_actions.py` and `frontend/src/components/ai/GovernedActionPanel.tsx`. Targeted tests pass (`test_ai_core_governed_actions`, `test_review_store_decide`, `test_ai_core_jobs`). Every write is operator-scoped. No external execution is added. The refusal boundary stands.
- **Readings that are live:** capability readiness, the telemetry snapshot (host, agents, security, model layer), the defensive evidence envelope, and the review queue. Each reports `unmeasured` where a source is absent, not zero.
- **Still unknown, on purpose:**
  - `production_reachability` is unknown for 226 of 233 capabilities. A registry "verified" means the evidence locator resolves to a file and symbol. It does not show production use. A static importer check found 1 of 233. Honest registration needs per-capability proof of production use. This is a curated batch, not started.
  - Detector drift and calibration have no measurement source in the repository. They stay unmeasured.
  - Tool denial count stays unknown. The AI Core builds a fresh `ToolBus` for each request, so its audit is empty at the start of every request. A measured zero would be a false reassurance. Counting denials needs a process-level bus that keeps its audit. That is a design change and needs an owner decision.
  - GPU stays undetected because `pynvml` is not installed on the host. That is an environment fact.
  - Model eligibility, `FEATURE_LIVE_TRADING`, and the XAUUSD readings are owner-environment values, not repository state.

## Update: AgentPhone adapter and presence reference match (2026-10-23)

- **Telephony (AgentPhone):** built and flagged off (`AGENTPHONE_ENABLED`). No number is bought, and no route places a call. The owner holds the number and monthly cost decision. Tests: `tests/unit/test_agentphone_adapter.py`.
- **Presence screen:** five reference cards (Presence, Model route, Agents, Risk, Market) sit around the core on the empty plane, in blue-indigo tokens. Readings are live where a source exists. Model route, Agents and Market are marked unknown, because no reading is wired to them yet. Each card opens its surface through the normal command path. Tests: `frontend/src/test/presence_reference_cards.test.tsx`.
- **The 9 presence and hub test failures:** fixed in the test harness (missing QueryClientProvider). The app root provides it, so production was not affected.
- **Not verified:** a real browser pass. The sandbox has no browser, so the visual match is checked against the reference picture by reading the code, not by looking at a rendered page.

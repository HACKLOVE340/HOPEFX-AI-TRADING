# What is left on the AI Core, and what still needs fixing

**Written 2026-09-06, measured not asserted.** Every count below came from
running a query against the tree, and each query is shown so it can be re-run.

This document exists because I reported the AI Core as "complete" and it is not.
What was built is the **engine** — spec §3's nine engineering concepts. What the
spec also describes — §4's department directory, §5 generative media, §6's
capability list, §7 skill tiers, §8 local model sizing — is untouched. And three
of the seven subsystems that *were* built have **no production caller**, which
is this audit's signature defect reproduced by the work meant to fix it.

---

## 1. Status of the subsystems that were dead code (re-measured 2026-10-24)

The original version of this section said three subsystems had no production
caller. That was true when it was written (2026-09-06) and is no longer true.
Each row below was re-measured on 2026-10-24 with the grep shown, excluding
tests. The earlier wording is kept out of this table on purpose: a stale
"dead code" claim is itself a defect, and it was still being read as current.

| Subsystem | Production callers (2026-10-24) | Status | Remaining caveat |
|---|---:|---|---|
| **Gateway** | `api/brain.py` and others; every model call | Load-bearing. Asserted by `tests/unit/test_no_model_call_bypasses_the_gateway.py`. | None measured here. |
| **Evals gate** | `set_eval_report(` ×2 (`ai/evals/runner.py:125` via `run_and_publish`, reached from `run_evals` in `api/safe_agent_platform.py:703`) | **Wired.** The runner exists and an operator can run it. | The scheduled run is **off by default** (`AI_EVAL_SCHEDULE_HOURS` unset). Each run is a paid model call, so turning it on is a spending decision for the owner. Until a run happens the gate refuses `no_eval_report`, which is the intended direction. |
| **Response cache** | `install_shared_cache(` ×3 (`core/startup_factories.py:725` at startup); the gateway client calls it on every request | **Wired.** Installed at startup with TTL 300s and max 512 entries, both from env with defaults. | A request is cached **only if it declares `tool_state`**. Measured production declarations: `api/ai_core_actions.py:128` and `security/llm_wrapper.py:90` (`STATELESS`, declared on purpose). So the cache is live but narrow. The TTL default is a value the code chose, not one the owner has approved. |
| **Tool bus** | `ToolBus.invoke(` callers: `api/ai_core_actions.py:211`, `ai/tools/mcp_readonly.py:171`, `ai/council/session.py:130`, `ai/agent/loop.py:247`, `ai/agent/runtime.py:209`. Built by `build_tool_bus` and installed at `core/startup_factories.py:1394-1396`. | **Wired.** `enforce_agent_action` is called from `ai/tools/bus.py:256` on every invocation. | Live-trading tools are refused unless `LIVE_TRADING_ENABLED` is set, which is intended. |
| **Sandbox** | `ai.sandbox.runner.run` callers: `monetization/marketplace_submission.py:330` (containment check before approval; unavailable sandbox fails the submission), `brain/llm_agent.py:603`, `research/__init__.py:442`, `core/strategy_dry_run.py:61` | **Wired.** Marketplace submissions run under the sandbox before approval. | `research/__init__.py` documents the sandbox as a **child process, not a kernel jail**. That containment limit is a known gap and needs a container or VM, which this repository does not provide. |

**What this changes:** the four "close it" items from the earlier table are
done in code: the cache is installed, the bus has a production caller and
registered tools, the sandbox is routed for marketplace submissions, and the
eval runner has a production path. What remains is the caveats above, and
every one of them is either an owner decision (eval-schedule spend, cache
scope and TTL) or an infrastructure limit (sandbox is not a jail).

**Eval schedule — DECIDED 2026-10-24: off (the default).** The scheduled eval loop
(`ai/evals/schedule.py`) stays unstarted by any process. Spend is not authorised.
The on-demand path (`run_evals`) is unchanged. No code change is needed, because
the default is already off. Turning it on needs a new owner decision and a budget.

---

## 2. The spec's §4–§8: not started

My plan's own self-review said so ("Not covered here, deliberately"), but the
summary I gave did not. Measured: **zero** of the department agents exist.

```
grep -rn "Compliance Guard|Execution Agent|Model Analyst|Research Scout|
         Code Auditor|Deploy Sentinel|Broker Liaison|Risk Monitor" --include=*.py .
→ no matches
```

| Spec § | What it describes | Built? |
|---|---|---|
| **§4 Cluster A** — Trading Core | 4 departments × (agent, actions, memory, awareness): Markets & Execution, Risk & Compliance, Research & Intelligence, Platform Engineering | **Mostly built, updated 2026-10-23.** Every named action is declared on the tool bus. Read actions have handlers. `place_order` and `cancel_order` also have handlers (97108ffcf, kept by owner decision 2026-11-23) at `LIVE_TRADING` behind a registry-issued approval that nothing in production issues, so they are unreachable outside tests; that is not evidence of live readiness. Per-department memory (`recall_memory`) is wired. Awareness watchers are registered for broker connection, drawdown, currency exposure against the 40% group limit (added 2026-10-23), regime shift and broken imports. **Still open:** orphaned-order flagging (needs a live broker in the watcher, which is not wired); commits touching security-sensitive files and CI failure patterns (the broken-imports watcher covers only part of this). The broker watcher now reads the live broker from `app_state`. Before this round it called the status check with no broker and alarmed on every run, even when connected. A missing broker still raises, on purpose. *Correction 2026-12-19:* confidence calibration is no longer open: `ai/awareness/watchers.py::_watch_confidence_calibration` reads `ai/core/calibration.py` and is registered at the `register("research_intelligence", "confidence calibration", ...)` call. |
| **§4 Cluster B** — Business Operations | 6 departments × 6 skills each (Design, Marketing, Social, Corporate Finance, Legal, Client & Ops) | **Partly built, read-only, 2026-10-23.** 36 skills in six departments, from the names in `AI_CORE_SPEC.md` §4. **11 have read-only handlers** (Design 1, Marketing 1, Corporate Finance 5, Legal 1, Client & Ops 3); the other **25 are declared with no handler**, so the bus refuses them with `tool_not_implemented`. The nine non-read-only skills (social posts, press response, investor updates, ad creative, email sequences, docx redline, internal comms, support triage, tenant provisioning) are declared as approval-gated and never handled. **Reachability:** the 11 handlers are callable only through `POST /api/ai-core/mcp` (viewer role, read-only, approval-free). The `/api/ai-core/tools/` allowlist does not include them. No UI lists the departments. **Unknown, not built:** agents (the spec names none for Cluster B, so the directory says unknown); awareness labels have no watcher; per-department memory is labelled, not measured. |
| **§5** Generative media | 3D avatar + TTS/viseme, image generation, video (phase 2), live news | **No.** Blocked on §8 for the self-hosted path. |
| **§6** Master capability list | ~25 capabilities | **Partially.** Guardrails, failure resilience, governance, observability and permission scoping are real. Deep reasoning, adaptive behaviour, multi-modal, plugin architecture, data residency are not. |
| **§7** Skill tiers | Plug-ins / Skills / MCP servers | **Tier 2 only**, and only as `.claude/skills/` for *development*, not as runtime agent skills. |
| **§8** Local model sizing | Pick a tier from real VPS specs | **Blocked on you.** `scripts/vps_capability_report.py` exists and must be run on the VPS. |

**The dependency that matters:** §4's departments are the thing that makes the
tool bus, the sandbox and the eval runner load-bearing. Building the departments
*is* what gives those three subsystems their production callers. Doing §4 first
closes §1's gaps as a side effect; doing §1's gaps first is busywork that §4
would rewrite.

---

## 3. Owner-blocked, unchanged

| # | Item | What is needed from you |
|---|---|---|
| 1 | **Rotate the exposed superadmin credential** — spec §12.6, "higher priority than everything above" | Where the exposure was seen. It is **not in this repository**: 4,301 blobs across all 194 commits, 13 patterns, zero matches. Rotation is still the fix; removing a secret from history does not un-leak it. |
| 2 | **VPS RAM/VRAM report** (§8, and §5 depends on it) | Run `scripts/vps_capability_report.py` on the VPS and paste the output. |
| 3 | **CodeQL: 2 critical / 12 high** | The rule ID, file and line from the Security tab. Unchanged across all 25 commits today, so nothing new was introduced — 3 of the 14 are attributable to the v0 merge. |
| 4 | **Two model artefacts fail integrity and do not load** | Which artefacts are canonical. |
| 5 | **Vercel** — `v0-new-project-8ud36nesln3` | Disconnect the integration. It is a scratch project hitting a free-tier daily deploy limit; not our code, and it will stay red until it is disconnected. |
| 6 | **Vendor accounts** for the model chain | Which of Anthropic / OpenAI / Google are contracted. A leg with no key is skipped, so an unconfigured chain silently has fewer legs than it appears to. |
| 7 | **Budget ceilings** | Per operator and global, per month. Defaults are $25 / $250, chosen conservatively, not by you. |
| 8 | **OANDA venue verification** | The adapter has never run against the venue. |

---

## 4. Audit items still open (non-AI)

| # | Item | Severity |
|---|---|---|
| 3 | F218 — re-measured: tables covered; 8 *columns* were not | ~~HIGH~~ **fixed** |
| 9 | Coverage measures 38.6% of the application | MEDIUM |
| 10 | `execution/` omissions, with measured debt | MEDIUM |
| 11 | F223 — 75 metric-named files, 1,125 assertion-free tests | HIGH |
| 21 | F216/F217 — the `data/` ↔ `data_layer/` boundary is undocumented | ~~MEDIUM~~ **fixed**: ADR 0013 (2026-09-09) and the `data/ is live runtime infrastructure` section of `CLAUDE.md` state the boundary. Checked 2026-10-24. |
| 22 | `REMEDIATION_PLAN.md` is stale | MEDIUM, **partly addressed, still open**: the plan now opens with a banner pointing to the measured `CORRECTION_REGISTER.md`. Its checkboxes are deliberately not ticked, and its `AI CORE — build (spec received, NOT started)` section still describes the pre-build state. Checked 2026-10-24. |

Closed: 3 (schema drift), 4 (money columns), 5 (**8 of 8** modules),
6 (crypto currency), 12 (coverage gate), 24 (dependency scan).

---

## 4a. Decisions the owner has not yet made (2026-10-23)

Asked on 2026-10-23. The question was skipped, so nothing below has been started.

| # | Decision | Options | What is blocked until then |
|---|---|---|---|
| A | Shape of the merged AI Chart / AI Strategy / Assistant page | (1) one page with tabs, old routes redirect to the matching tab; (2) Assistant as host, Chart and Strategy as panels inside it; (3) keep the pages separate and change only the navigation | Any route, navigation or page change for these three. |
| B | Cluster B (six business departments, six skills each) | (1) build from the skill names in `docs/audit/AI_CORE_SPEC.md`, read-only, and mark anything the spec does not name as unknown; (2) wait until the owner lists the 36 skills | All of Cluster B. The skill names are not in the repo, so building it now would mean inventing them. |

**Browser verification is still blocked.** Playwright is installed, but its browser download failed in this sandbox (the download host is not on the allowlist). Every visual item stays unverified until a redeploy is checked by a person, or a browser is made available.

## 5. Recommended order

1. **The three owner decisions that cost nothing to make** — Paystack FX rate,
   `TickQuality.UNKNOWN`, Stripe hardening. Being fixed now.
2. **§4 Cluster A — Trading Core departments.** Four departments, each with a
   real action registry on the tool bus. This is what turns the bus, the
   sandbox and the eval runner from tested code into running code, and it is
   the half of §4 that touches money and therefore matters most.
3. **The eval runner**, once departments give it something to evaluate.
4. **§4 Cluster B — Business Operations.** Six departments, no money path,
   safe to build after A.
5. **§5 generative media**, only once the VPS report (owner item 2) lands.

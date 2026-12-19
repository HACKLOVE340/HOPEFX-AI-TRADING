# Document 1 — Verified Index, Draft Boundaries & Compaction Status

**Date:** 2026-12-17 · **Status:** Uncommitted study draft (**zero production edits, zero commits, zero PRs**) · **Waiting on:** Document 1 verbatim (if needed) + Document 2

> **Honesty notice — why verbatim text of Drafts 1–9 is NOT in this folder yet:**
> On Turn 21, the full 9-draft Document 1 was pasted directly into one very large chat message.
> Immediately after the first read-only directory check (`ls -la docs/ai/research/2026-11-27 docs/ai/research/2026-11-26`), the platform condensed the conversation into session memory before any `write_file` call could persist the raw paste to disk.
>
> To obey the measurement-honesty rule (never present recalled/reconstructed text as verbatim), **this file records ONLY facts verified from:**
> 1. `docs/ai/research/ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md` (already on disk, created on Turn 1 while the raw text was in context and verified against primary sources on 2026-12-17), and
> 2. The exact Turn 21 session-memory capture of the 9 draft titles, section ranges, stopping points, and defects.
>
> **No verbatim checklist bullets, paper titles, or code snippets were reconstructed from memory here.** Anything whose verbatim wording was lost to compaction is explicitly marked `RAW TEXT COMPACTED`.
>
> **How to prevent compaction loss for Document 2 (and if you want verbatim capture of Document 1):**
> - **Best:** Attach `.md` / `.txt` files directly (they land on disk as workspace files and are never lost to chat compaction), **or**
> - Paste **1–2 drafts per message** so each message can be written verbatim to `docs/ai/research/2026-12-17/raw/` as the very first tool call.

---

## 1. The 9 Concatenated Drafts — Verified Structure & Where Each Stops

| # | Opening Title / Framing (from gap map & session capture) | Sections / Scope | Where It Stops | Verbatim Capture Status |
|---|---|---|---|---|
| **Draft 1** | *The Anthropic Frontier Research Compendium: Inner Workings, Stress-Testing, and Real-World Impact* | Executive Blueprint (claims 224 posts; pillar counts `50+35+41+30+32+26+22` sum to **236**), Pillars I–VIII, Master Synthesis Matrix, Technical Appendix chronological index (Dec 2021 – Dec 2026) | `Conclusion: The Integrated Research Trajectory` (4 points) | `RAW TEXT COMPACTED` |
| **Draft 2** | *Engineering Manual, Algorithmic Blueprints, and Operational Protocols* | Tripartite (*How / Mistakes / Best Way*): `§1 (1.1–1.9)`, `§2 (2.1–2.8)`, `§3 (3.1–3.6)`, `§4 (4.1–4.6)`, `§5 (5.1–5.5)`, `§6 (6.1–6.5)`, `§7 (7.1–7.5)`, `§8 (8.1–8.2)`, `§9 (9.1 Comparative Ref, 9.2 Top-10 Failure Modes, 9.3 Checklist A [5 items] & Checklist B [6 items])` | End of `§9.3 Checklist B` | `RAW TEXT COMPACTED` |
| **Draft 3** | *The Architectural and System Blueprint: Claude & the Claude Interface* | Executive Taxonomy; Modules `1 (1.1–1.4)`, `2 (2.1–2.7)`, `3 (3.1–3.3 blueprints)`, `4 (4.1 Top-8 Failure Modes, 4.2 Production Verification Checklist: 10-item box + 5 bullets)` | 5th bullet of `§4.2` — ends `if an endpoint hangs` (no trailing period) | `RAW TEXT COMPACTED` |
| **Draft 4** | *The Definitive Anthropic & Claude Architectural Blueprint* | `§1–§7` (serving, KV-cache, thinking, safety, tool/MCP, UI, Clio DP), `§8` blueprints (`8.1` Rust MCP, `8.2` TS lexer, `8.3` Python client), `§9` (`9.1–9.2` failure post-mortems, `9.3` 8-box gate + 5 invariants) | Invariant #5 of `§9.3` | `RAW TEXT COMPACTED` |
| **Draft 5** | Continuation (`No, that is not all...`) | `§10–§16` (pre-training/µP, RLVR/GRPO, Claude Code internals, MCP spec, Gated SAEs/Transcoders/K-FAC, 2026 R&D swarm/blackboard/dual-observer, system prompt 5 invariants), `§17` Python orchestrator (`ProductionClaudeEngine`), `§18` 6-point stack summary | End of `§18` | `RAW TEXT COMPACTED` |
| **Draft 6** | *Anthropic Research & Engineering Compendium: The Complete Operational Manual* (abridged) | Partial expansion of Pillars 1–7, Chat Interface/Artifacts (incl. Chat vs. Cowork Artifacts: `cowork-artifact://local`, 100 MB / 25k docs, `window.claude.complete()`), 5-item Verification Checklist | 5th bullet of checklist | `RAW TEXT COMPACTED` |
| **Draft 7** | Continuation — Volumes I–VII, Papers 1–224 | `Vol I (1–50)`, `Vol II (51–85)`, `Vol III (86–126)`, `Vol IV (127–156)`, `Vol V (157–188)`, `Vol VI (189–214)`, `Vol VII (215–224)` | 7-item Master Operational Verification Checklist | `RAW TEXT COMPACTED` |
| **Draft 8** | Continuation — *Master Production Architecture: The Unified Anthropic Stack* | Pillars 1–7 (Merkle-BLAKE3 cache, Triton JumpReLU clamp, thinking engine, dual-iframe + Cowork FS HTML/JS, swarm orchestrator, Length-Normalized DPO, invariant matrix) | 8-item hardcoded ASCII `[ PASS ]` audit checklist | `RAW TEXT COMPACTED` |
| **Draft 9** | *The Definitive Master Compendium — Final Consolidated Edition* | **Part 0 Verification Ledger** (14-row confirmed/corrected/reconstructed/unverified table), Parts I–VII (**entries 1–58**: `I 1–14`, `II 15–26`, `III 27–34`, `IV 35–45`, `V 46–50`, `VI 51–56`, `VII 57–58`), **Part VIII Unified Production Recipe + 3 invariants**, Part IX Final Coverage Statement | End of `Part IX` | `RAW TEXT COMPACTED` *(Part VIII 3 invariants & key ledger items are preserved in `ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md`)* |

---

## 2. Verified Defects & Contradictions in Document 1 (Do Not Reuse Blindly)

Copied strictly from `docs/ai/research/ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md` §3–§4 and the Turn 21 capture:

- **Draft 1:** Pillar counts (`50+35+41+30+32+26+22`) sum to **236**, not `224`. Duplicate `$4.6M blockchain smart contract exploits` entry (`Dec 1, 2025` and `Dec 1, 2026`).
- **Draft 2:** `§3.2` cites 90-day CVD vs. Draft 1's critique of 90-day windows.
- **Draft 3:** Garbled LaTeX/KaTeX in `§1.1–1.4`; `§2.3` says strip `<thinking>` (contradicts Draft 9: pass signed `thinking` and `redacted_thinking` blocks back verbatim inside an active tool-use loop); `§2.5` uses `(W/28)*(H/28)` vs. Anthropic's `W*H/750`; `§3.2` imports unused `axios` and hardcodes `claude-3-7-sonnet-20250219` + legacy beta headers; `§4.1` diagram labels/order mismatch body headings; `§4.2` last bullet ends without a period (`if an endpoint hangs`).
- **Draft 4:** `§8.1` Rust MCP server syntax bug `"2.0".to_string>` (should be `.to_string()`); `§8.2` `ClaudeStreamLexer` calls `chunk.indexOf("<antArtifact")` on single deltas (misses split tags); `§8.3` hardcodes `claude-3-7-sonnet-20250219` + legacy beta headers.
- **Draft 5:** `§14.1` puts non-differentiable `Step` inside the Gated SAE L1 loss; `§17` `ProductionClaudeEngine` uses MCP's `"inputSchema"` instead of Anthropic Messages API `"input_schema"`; hardcodes legacy model IDs.
- **Draft 6:** `§2` uses `claude-usercontent.com` (real domain: `claudeusercontent.com`), calls `doc.open()/write()` on null-origin sandboxed iframe, and `ArtifactCompilationHarness` passes raw source to `new Function(...)` without calling `Babel.transform`; checklist has malformed checkboxes (`[**...`).
- **Draft 7:** Heavily padded/duplicated (e.g., Sleeper Agents in `#13` and `#96`; Sandbagging in `#19` and `#115`; Collective CAI in `#11` and `#190`; multi-agent red teaming in `#25` and `#104`; `#18/#19` overlap Draft 6 `1.1/1.4`; `#59/#19`); mixes external papers without lab attribution (Gao et al., Arditi et al., Rajamanoharan et al., Santurkar et al., Wang et al. IOI, Cunningham et al., Marks & Tegmark, Conmy et al. ACDC, Zou et al. GCG, HarmBench, PagedAttention, YaRN, SmoothQuant, GRPO); `#52` reverses induction head (`[A][B]...[B] => [A]` instead of `[A][B]...[A] => [B]`); `#151` counts only one matrix for a 34M×8192 SAE (`278B` vs. `~557B` encoder+decoder); `ExtendedThinkingSampler` never stops on a model-emitted `</thinking>` before `budget - 5`; malformed checkboxes.
- **Draft 8:** `hashlib.blake3()` does not exist in Python stdlib; `bytes(token_chunk)` raises `ValueError` for token IDs `>= 256`; missing `Tuple` import in P2/P5/P6; Triton `ASL3SafetyAuditor` passes `None` for `W_enc_ptr` and `Thresholds_ptr`; `ExtendedThinkingEngine` leaks raw `<thinking>`, double-emits `thought_chunk`, and strips `<thinking>` from all assistant turns; P4 reverse `postMessage` relay lacks `event.source === innerSandbox.contentWindow` / origin check and omits `connect-src 'none'` on relay; hardcoded `[ PASS ]` banner.
- **Draft 9 Part 0 downgrades & live corrections (2026-12-17):**
  - Merkle-BLAKE3 KV caching, ASL-3 Triton clamping `x' = x - (x·v)v`, `T(N) = W/N^λ`, and 7-vol/224-paper split are `RECONSTRUCTION` / organizational.
  - "1/3 tokens self-checking / 2/3 sessions" is `UNVERIFIED`.
  - *Evidence from scaling agents*: **100 vs. 10 agents** hit 95% of score **~10× faster** using **1.14× output tokens** on Claude Fable 5.2 (~2× faster on an early antibody-design test); ~43,000 concurrent agents vs. ~5,300 employees.
  - *AI for scientific discovery* (207,049 sessions): Claude / Claude Code task shares — Data analysis `33.7% / 48.1%`, Writing `32.0% / 17.6%`, Data gathering `11.5% / 11.9%`, Reading `7.6% / 3.7%`, Theoretical `5.0% / 4.7%`, Design `4.7% / 7.7%`, Ideation `4.2% / 2.1%` (Other `1.3%` on Claude).
  - Draft 9 `#12` Constitutional Classifiers: first author is **Sharma et al.** (arXiv:2501.18837, Feb 2025), not "Shen et al., Jan 2025". CC++ (Jan 2026, arXiv:2601.04603v1) is a two-stage cascade.
  - Draft 9 `#32/#33` ASL-3 "May 2024" date is `UNVERIFIED` (not re-fetched; likely conflated with RSP v2 Oct 2024 or ASL-3 activation May 2025).

---

## 3. Companion File in This Folder

- **[DOC1_01_REPO_AUDIT_TOPICS.md](DOC1_01_REPO_AUDIT_TOPICS.md)** — Verified, read-only HOPEFX repository audit split into standalone, fixable topics (`T-01`–`T-23`), based strictly on commands run on 2026-12-17 against commit `27ed978` (PR `#551` merged at `bfb3b06`) and `docs/ai/research/ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md`.
- Once verbatim drafts of Document 1 (if re-sent as file/chunks) and Document 2 arrive, we will save raw copies in `docs/ai/research/2026-12-17/raw/` and add the per-draft verbatim checklist files (`DOC1_D1..D9`, `DOC2_*`) plus register them in `docs/REGISTRY.toml` before any commit.

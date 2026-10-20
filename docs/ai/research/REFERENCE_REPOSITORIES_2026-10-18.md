# Reference repositories: register and inspection status

**Date:** 18 October 2026 · **Status:** register only. Metadata was retrieved from the GitHub API. Nothing below has yet been deep-inspected, and no entry is an approved dependency.

**Rules that apply (from `docs/audit/MASTER_REPOSITORY_TRUTH_AUDIT_COMPLETE_2026-10-18.md`, section 7.9):** pin an exact commit before any implementation claim; preserve licence and attribution; extract patterns, not unrelated systems; keep reference code isolated; never add a reference path that bypasses risk, approval, kill switch or audit; record which reference informed each implemented capability.

**Pin column meaning:** the default-branch commit at retrieval time. It is **not** a reviewed pin. A reviewed pin is recorded only after deep inspection.

## Register

| Reference | Role in HOPEFX (from the audit) | Repository | Licence (GitHub) | Pin (default-branch HEAD at retrieval) | Inspection status |
|---|---|---|---|---|---|
| APEX-UI | Spatial AI command-centre and presence reference | `RubenM1990/APEX-UI` (MIT) | MIT | `a8732fad1078a809cadfa810cb0d89cf4445dbed` | Metadata only. Note: its description says the humanoid particle figure is **not** included. |
| BOPS | AI operating model; governed task execution | `OrgoAI/bops` (owner-supplied URL: `https://github.com/OrgoAI/bops`) | **FSL-1.1-ALv2** (Functional Source License, read from `LICENSE`; GitHub reports NOASSERTION) | `62c7f98d8873707cf792ee518e06868d4f622cde` | Deep-inspected read-only on 2026-10-19; see `BOPS-REFERENCE.md` in the design project for source paths. **Patterns only.** FSL restricts competing use of licensed code and converts to Apache-2.0 two years after each release. No BOPS code, screenshots, assets, branding or copy is reused; any future code reuse needs legal review. |
| REA | Evidence-driven inspection and verification | `morluto/rea` (owner-supplied; description: "Reverse engineer anything with agents") | MIT | `093ce695f0a7c3407c7fde520ed8b20c0981b408` | Metadata only. Fits the evidence role. Not `react-toolbox`, which an earlier search returned. |
| OpenTerminal | Provider-backed research and workspace | `ErTasselli/OpenTerminal` | MIT | `aed097c680cd8ec1c391ae06966babe7d6d91fc6` | Metadata only. Its description: free public market data, no API keys. Check that it matches the audit's role before inspection. |
| OpenBB | Data and agent/MCP support | `openbq-org/OpenBB` (the audit's `OpenBB-finance/OpenBB` redirects here) | **NOASSERTION**: GitHub could not classify it | `cbf37e1f98a61d4e17ff1df43441fd4004774cac` | Metadata only. The licence must be read from the repository before any reuse. |
| ManimGX | Explanatory visual artefacts (linked to evidence) | `academa-labs/manimgx` | MIT | `cfd33af5aa7cc0d6aa7dfe13919744e2124629dc` | Metadata only. |
| NautilusTrader | Deterministic execution, backtest, replay, canonical results | `nautechsystems/nautilus_trader` | **LGPL-3.0** | `6875261266758e379d7af4213b327ea78fa8da01` (`develop`) | Metadata only. Copyleft: patterns only, no code copied without a licence review. |
| QuantConnect LEAN | Backtest and live-engine reference | `QuantConnect/Lean` | Apache-2.0 | `d4cac37514427c84d40064cecbf3f0e6be4b0137` | Metadata only. |
| Freqtrade / FreqAI | Strategy and ML trading reference | `freqtrade/freqtrade` | **GPL-3.0** | `23eeadc864352d3c1af8b6cf80bdf30ff17849a3` (`develop`) | Metadata only. Copyleft: patterns only. |
| Hummingbot | Market-making and connector reference (incl. MCP) | `hummingbot/hummingbot` | Apache-2.0 | `9af100d6822da7d2d0291a906c730ef172284ee2` | Metadata only. Order-capable: must stay behind risk management and kill switch. |
| vn.py | Trading platform reference | `vnpy/vnpy` | MIT | `c6e231caf32b7fc97e6459817fff66458cf7e7c4` | Metadata only. |
| NVIDIA Model-Optimizer | Optional optimisation worker | `NVIDIA/Model-Optimizer` | Apache-2.0 | `d7cbff3486a3ffb1a357e32d9810da0bfc649709` | **Installed as adapted skills** (see below). Scripts are unreviewed and not executable here. |

Other references in the audit (section 7.8) are listed there but are not in this register yet: TradingView Lightweight Charts, Strata Pro Crypto UI, Open Exchange Trading UI, Wick trading web components, CCXT, Jesse, and the `esvhd/pypbo` link in the research notes. Each needs the same metadata step.

## Installed now: NVIDIA Model-Optimizer skills (owner-approved)

- **Canonical, unmodified tree:** `.claude/skills/_vendor/modelopt-d7cbff34/skills/` (100 files, 16 skill folders including `common`). Scripts have their execute bits removed.
- **Adapters:** `.claude/skills/modelopt-<name>/SKILL.md` (16). Each states what applies in HOPEFX, what is blocked, and points to the canonical file. Each passes `manage-local-skills/scripts/validate-skill.mjs`.
- **Licence:** `.claude/skills/licenses/ModelOpt.Apache-2.0.txt`, with a copy beside the canonical tree.
- **Not installed:** the upstream `.mcp.json` (it starts a remote MCP server) and the `plugins/modelopt/agents/` sub-agent definitions (they would grant tools). Installing either needs a separate approval.

## Open items

1. **BOPS:** owner-provided URL was deep-inspected read-only at the pin above; it is a workflow reference only. No code/assets are reused. REA's owner-provided URL is known but remains metadata-only and needs separate deep inspection.
2. **Deep inspection, one repo at a time.** For each entry: read the licence file, identify the reusable pattern, record the reviewed pin, write an adapter in `.claude/skills/`, and add tests. Start with the three MIT or Apache entries whose roles are clearest (Hummingbot's risk-relevant parts, ManimGX, and OpenTerminal).
3. **OpenBB licence.** Read it from the repository, since GitHub returned NOASSERTION.
4. **Copyleft references (NautilusTrader, Freqtrade).** Patterns only, with a recorded licence review before any code is brought in.

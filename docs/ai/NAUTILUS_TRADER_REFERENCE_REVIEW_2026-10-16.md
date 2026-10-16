# NautilusTrader reference review, blocker measurement and proposed first experiment

Date: 16 October 2026 (Africa/Lagos).
Reference: https://github.com/nautechsystems/nautilus_trader, pinned at
`5b88254a689a3f87bb538a576d4c03f1277ca78c` (committed 2026-10-17 per its own log; reviewed 2026-10-16),
shallow source checkout at `/home/user/refs/nautilus_trader`.
Policy this review serves: `docs/ai/REFERENCE_INTEGRATION_POLICY.md` (rules R-1..R-14).

**What this was:** a targeted source and documentation review of the pinned commit — README, Python
package manifest, migration guide, selected Rust backtest code, and the official docs for architecture,
installation, integrations and backtesting. **What it was not:** no package was installed, no strategy
was run, no HOPEFX integration was implemented and no NautilusTrader test suite was executed.

**Classification:** an event-driven trading engine and library. Its best initial fit for HOPEFX is a
**separate simulation and replay verification worker for existing accounting defects** — a
recommendation, not a compatibility result. If an existing HOPEFX test already covers a workflow well,
do not add a second engine merely because it is available. A full engine replacement would require a
separately reviewed architecture decision and migration plan; nothing here authorizes one.

## Claims verified in the pinned source by this programme

| Claim | Verification at `5b88254…` | Grade |
|---|---|---|
| Version | `python/pyproject.toml`: `version = "2.0.0rc8"` | source-confirmed |
| Python requirement | `python/pyproject.toml`: `requires-python = ">=3.13,<3.15"` | source-confirmed |
| Licence | `python/pyproject.toml`: `license = "LGPL-3.0-only"`; `LICENSE` is the GNU Lesser General Public License v3 text | source-confirmed |
| The reviewed Rust files exist | `crates/backtest/src/engine.rs` (164 KB), `crates/backtest/src/result.rs` (54 KB) | source-confirmed |
| v1/v2 share an import name with different APIs | `MIGRATION_V2.md` present (61 KB) | source-confirmed |
| Adapters shipped in the source | `python/nautilus_trader/adapters/` contains 19 entries: `architect_ax, betfair, binance, blockchain, bybit, coinapi, coinbase, databento, deribit, derive, dydx, hyperliquid, interactive_brokers, kraken, lighter, okx, polymarket, sandbox, tardis` | source-confirmed |
| OANDA / MT5 support | **Absent from the source**, not merely from the docs: no path under `python/` matches `*oanda*`, `*metatrader*` or `*mt5*`, and `docs/integrations/index.md` has 0 mentions. 19 integration documents exist. | source-confirmed absence |
| A sandbox execution adapter exists | `python/nautilus_trader/adapters/sandbox` — the right shape for an isolated simulation worker | source-confirmed |
| Scope exclusions | `README.md:152`: "UI dashboards, distributed orchestration, and built-in AI/ML tooling are out of scope to maintain focus on the core engine and ecosystem sustainability." | source-confirmed (the owner's finding, quoted) |
| Any agent/MCP integration | No MCP surface found in `*.py`/`*.toml`; it is an engine/library with no HOPEFX agent integration | not established |
| Its own AI policy | `AI_POLICY.md` requires a human contributor to review and take responsibility for AI-assisted work — worth reading before any contribution to that project | source-confirmed |
| Nothing was run | No install, no strategy, no test | — |

### The measured blocker

**This environment has Python 3.11.2 only** (`/usr/bin/python3.11`; `python3 -V` → 3.11.2, and the
repository venv is 3.11.2). The pinned NautilusTrader v2 requires `>=3.13,<3.15`. An install into the
existing interpreter is therefore impossible, and v1 is not a substitute — v1 and v2 share an import
name with different APIs, so mixing them in one environment produces failures whose cause looks like
application code.

Consequence, stated plainly: **REF-01 is blocked on provisioning a separate 3.13–3.14 interpreter and a
separate environment**, which is where the experiment must run. HOPEFX's interpreter must not be changed
for this. Neither the wheel's existence nor its hash has been verified from this environment, and the
review does not claim otherwise: a source manifest version is not proof of a published artifact. That
verification is the first acceptance check of REF-01, before any code is written.

## Proposed first experiment (deferred; not authorized by this review)

Scope: **one existing paper/replay accounting defect**, not a migration.

1. **Fixture first.** A small hand-computed scenario: initial balance → entry → quote move → partial
   close → full close → final positions and ledger, with spread, fees, contract size, instrument
   precision, netting/hedging and leverage stated explicitly. Independent economic invariants and
   hand-calculated small fixtures, because both engines can share a faulty assumption.
2. **Run it twice:** once through HOPEFX's existing implementation, once through an isolated
   NautilusTrader simulation in its own environment.
3. **Compare normalized evidence:** the source event sequence, money and quantity precision, timestamps,
   instrument/venue identifiers, seed where applicable, clock and timezone, fill/latency assumptions, and
   the resulting balances and position transitions. Export normalized evidence and reproducibility
   hashes rather than trusting summary P&L.
4. **A mismatch is evidence to investigate, not proof that Nautilus is right or that HOPEFX is wrong.**
   Report exact discrepancies and limitations.
5. **Verify the meaning of the instrument.** `XAUUSD` must be the intended spot/CFD contract — not
   `GLD`, not a futures contract, not an index proxy (R-6).
6. **Prove the user-visible result separately.** Fills → balance/equity/P&L → positions → Recent Trades
   and performance → interruption and restart recovery. A historical replay cannot prove UI updates or
   restart recovery. Measure resource overhead before enabling any shared worker.
7. **Exposure, if it closes an existing acceptance gap:** typed actions only — submit replay, inspect
   status, cancel, retrieve results — through the canonical ToolBus and job runner, with tenant, role,
   strategy revision, dataset identity/hash, instrument definition, quotas and total deadlines
   validated; approved strategy artifacts only (no arbitrary Python, R-11); idempotency, isolated run
   directories, bounded queues, audit correlation and safe cancellation.

**Hard constraints (R-1, R-10, R-11):** no live execution clients, no broker credentials, no production
credentials, no live/paper engine replacement, no model promotion, no change to HOPEFX's system of
record. Trained-model promotion and live signals remain OFF under the existing owner decisions.

## Licence obligations to record

LGPL-3.0-only is not MIT. If NautilusTrader is ever linked or distributed with HOPEFX, the obligations
that follow include the licence and notice text, the availability of corresponding source for the
LGPL-covered work as modified, and any relinking rights that apply to a combined work. This review does
**not** settle legal compatibility with HOPEFX's AGPL-3.0 licence, and it is not legal advice — it
records what the pinned manifest declares so that the question is asked before code is linked, not
after. A separate environment with no code sharing (the recommended worker shape, which drives the
engine as a subprocess or over its own Python API in its own interpreter) is the arrangement that keeps
this question small.

## Crosswalk

| Claim/area | Status for HOPEFX |
|---|---|
| Event-driven backtesting core (quote/trade/bar/order-book, multi-venue) | **advertised + source-confirmed** (Rust engine in the pinned tree); not test-proven here |
| Deterministic fixtures and fill/balance/position comparison | **deferred** — REF-01, the experiment above |
| Normalized evidence export and reproducibility hashes | **deferred** — acceptance check inside REF-01 |
| Agent access | **not established**; if built, narrow typed jobs through the existing ToolBus only |
| Python 3.13–3.14 requirement | **blocked** in this environment (3.11.2 only) |
| OANDA / MT5 adapters | **not present in the source** — do not infer support for HOPEFX's broker path |
| Binance / Bybit / Interactive Brokers adapters | present in the pinned source; not exercised here |
| Sandbox adapter | present — matches the isolated-worker requirement (R-10) |
| Dashboards, distributed orchestration, built-in AI/ML | out of its scope by its own README; HOPEFX keeps its own (R-9) |
| Ledger / OMS / event bus replacement | **not authorized** by any reading of this review |

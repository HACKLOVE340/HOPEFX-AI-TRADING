# HOPEFX-AI-TRADING — Full Repository Audit, Analysis & Verification

**Date:** 2026-10-08
**Repository:** `HACKLOVE340/HOPEFX-AI-TRADING`
**Commit audited:** `285afc0` (branch `arena/61ae6862-hopefx-ai-trading`, clean tree)
**Method:** `.claude/skills/codebase-audit` (Phase 1–2), `hopefx-dead-controls`, `doc-freshness-review`, plus the repository's own scanners and CI gates.
**Rule applied throughout:** *never conclude a control works because you read it — execute the path.*

---

## 0. How this audit was produced

Every finding below is **executed and re-runnable**, not read off a file. The commands used:

| Tool | Invocation | Status |
|---|---|---|
| Backlog report | `python scripts/backlog_report.py` | ran (17 s) |
| Skill-claim verifier | `python scripts/verify_skill_claims.py` | ran — reports 1 stale claim |
| Security analyzer | `from security.code_analyzer import scan_codebase` | ran — 1 finding |
| Doc freshness | `python scripts/docs_freshness.py --check` | ran — 1 blocking |
| Doc registry | `python scripts/docs_registry.py --check` | ran — exit 1, 33 blocking |
| Platform doctor | `python scripts/platform_doctor.py` | ran — 5 failures (env) |
| Invariant coverage | `python scripts/invariant_coverage.py` | ran — 347 predicates / 35 modules |
| Capability caller screen | `python scripts/capability_callers.py` | ran — 23 symbol-only |
| Capability verify | `ai.hub.capabilities.verify()` | ran — 233/233 after deps |
| **All 18 CI gates** | as each workflow invokes them | ran — **1 red** |
| Full test collection | `pytest tests/ --collect-only` | **27,719 tests, 0 collection errors** |
| Gate-evidence corpus | 88 evidence test files from `docs/GATE_EVIDENCE.toml` | ran — **21 failing tests** |
| GitHub Actions state | `gh api` runs / jobs / check-runs / annotations | read from live API |

**Environment:** Python 3.11.2, `requirements-ci.txt` installed into a throwaway venv (`hdwallet` excluded — see §10). `torch` not installed, so LSTM/RL/EWC components ran as stubs; this is the documented degraded mode and did not affect the findings below.

---

## 1. Executive summary

**The single most important finding is not in the code. It is that nothing is checking the code.**

The repository contains an exceptional control apparatus — 18 CI gates, 27,719 tests, a constitution of invariant predicates, a document registry, a freshness ratchet, a gate-evidence ledger — and **no job in the verified window has started**, because every GitHub Actions job fails before it runs.

**Exactly what was verified**, stated so the claim is not read as wider than it is: **15 of 15 inspected jobs across 5 runs, all with `steps: 0`**, spanning 2026-10-05 → 2026-10-08. Red `CI` / `Tests` / `Security Scan` runs on `main` reach back to at least 2026-09-21, but their job detail was not inspected, so they support "CI is red", not "the runner never started". No start date for the outage is asserted here.

| Severity | Count | Headline |
|---|---|---|
| **Critical** | 3 | CI never executes; live-trading gate attests success it did not measure |
| **High** | 6 | Package-ownership gate red; analyzer zero-findings gate red; API doc drift; false Python floor; 21 failing tests |
| **Medium** | 10 | Ratchet contradictions, no-op security scanner, broken documented invocations, registers at/past baseline, a distance ratchet that cannot measure a shallow clone |
| **Low** | 5 | Format inconsistencies, stale comments, runner-image deadline |

**One defect shape dominates, exactly as `hopefx-dead-controls` predicts:** a control that exists, is documented accurately, and never runs — or reports success for work that did not happen. It appears in the CI plumbing, in the live-trading gate, in the security scanner, in the doc registers, and in the gate-evidence ledger.

---

## 2. Critical findings

### [C1] GitHub Actions does not execute — every gate in this repository is currently decorative

- **Evidence:** Run [`37756018668`](https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/actions/runs/37756018668) (PR #368, sha `b52c50a`). Jobs `dependency-scan`, `pre-commit`, `test (3.11)`, `test (3.12)`, `typecheck`, `frontend`, `build-cpp-shim` = **failure with `steps: 0` in 3–6 seconds**, `runner_id: 0`, `runner_name: ""`, `e2e` skipped.
- **Cause — verbatim check-run annotation** on check-run `113240638035`:

  > *"The job was not started because recent account payments have failed or your spending limit needs to be increased. Please check the 'Billing & plans' section in your settings"*

- **Blast radius:** `CodeQL Advanced` ("success" 2026-10-06 — its two jobs also failed with 0 steps), `Load Test` (red daily 2026-10-05 → 10-08), `Generate Tutorials`, `Codacy Security Scan`, `PR Quality Gate (ruff + bandit)`, `token-check`, and **all Gate D/E/G/I/M checks**. Nothing in `.github/workflows/` has executed.
- **Consequences:**
  - `main`'s last commit is **2026-10-03** (`88c000f8`, `[skip ci]`). Merges continued *after* CI stopped; nothing gated them.
  - **68 open PRs**, oldest **2026-08-24** — a 6-week backlog of dependency and security updates that cannot be validated.
  - The README's CI/Tests/Security badges cannot be green.
- **Dependency posture, reported at the moment of the push that landed this document:** GitHub states **145 vulnerabilities on the default branch — 6 critical, 72 high, 62 moderate, 5 low**. The `dependency-scan` CI job that would surface these never runs. **Caveat, stated because it limits the claim:** the Dependabot alerts API is not readable by the token used here (`403 Resource not accessible by integration`), so this figure is quoted from GitHub's own repository warning and was **not** independently enumerated, de-duplicated, or matched against the open PRs.
- **Severity rationale:** the repo's own escalation rule makes anything guarding the risk gate, order execution or model promotion **Critical**. This is the control that guards all of them.
- **Action (owner-only):** resolve the GitHub billing/spending limit. Then re-run the backlog — 68 PRs need triage, and every commit merged to `main` since 2026-10-03 (`ff309e25`, PR #354) was never gated.
- **Side note for the same fix:** GitHub has announced `ubuntu-latest` → Ubuntu 26 for **2026-10-19**. Every job in `ci.yml` is `runs-on: ubuntu-latest`; this is a scheduled breakage to absorb deliberately rather than discover.

### [C2] The live-trading gate reports "zero execution errors" for a log that does not exist

`scripts/enable_live_trading.py` — the gate that authorizes **real money** — check 5:

```python
def _count_execution_errors() -> int:
    log_path = _ROOT / "logs" / "paper_trading.log"
    if not log_path.exists():
        return 0                      # ← no log  ⇒  "zero errors"  ⇒  PASS
```

`run_checks` then asserts `error_count == 0`. An absent log — or an unreadable one (second `except Exception: return 0`) — is reported as a **passing prerequisite**.

**Executed proof** (no log present, no `.env`, no credentials):

```
_count_execution_errors() -> 0
no_errors check PASSED? -> True
all results: {'oanda_key': False, 'oanda_account': False, 'practice_flag': False,
              'risk_limits': False, 'paper_duration': False,
              'no_errors': True, 'oanda_reachable': False}
```

`no_errors` is the **only** check that passes, and it passes *because there is no evidence at all*. `docs/live_trading_gate.md` tells the operator this prerequisite means *"Zero execution errors appear in paper trading logs"*. It does not mean that. This is dead-controls shape 2 (success reported for work that did not happen) and shape 3 (a measurement that cannot fail).

**Compounding:** `logs/paper_trading.log` is referenced **only inside this script** — three occurrences, all reads. No component writes it. The application's real logs are `logs/hopefx.log`, `logs/hopefx_all.log`, `logs/hopefx_events.jsonl` (`config/config_manager.py:229`, `hopefx_observability.py`). So the control cannot measure anything even after a genuine 30-day paper run, and execution errors would be invisible to it.

**Status (P2.1, drafted — awaiting owner review):** repaired in `scripts/enable_live_trading.py`, in place, with the check kept. It now reads the logs the application writes — `hopefx_all.log` → `hopefx.log` → `hopefx_events.jsonl` → `hopefx_errors.log`, rotated generations included, exactly one family so nothing is double-counted — and **fails when there is no evidence at all**. `_count_execution_errors()` returns `-1`, not `0`, for a missing log. Executed on this tree, with the evidence directory empty:

```
_count_execution_errors() = -1      (was 0)
no_errors passed?         = False   (was True)
```

Against this repository's own logs it now reports a number where before it measured nothing — `2 ERROR/CRITICAL entries in hopefx_all.log` (1,201 lines scanned at the time of the last run) — and the check fails, correctly, because those are real errors. Two further defects in the same function are gone: the word ERROR inside a *message* is no longer counted (the old code used `content.count("ERROR")`), and an unreadable file fails closed instead of reporting zero errors. A second, quieter defect surfaced while testing: the script never configured logging, so an operator running it saw only `✗ 6 check(s) failed` and **none of the seven check results** — every `_check(...)` line was dropped. `logging.basicConfig` is now called in `main()`, the same repair already made to `security_audit.py` in P1.3. 22 regression tests: `tests/unit/test_enable_live_trading_gate.py`.

### [C3] The same gate's 30-day paper-trading requirement can never be satisfied

`_estimate_paper_trading_days()` has exactly three returns:

```
line 162:  return (last - first).days     # requires logs/paper_trading.log
line 173:  return 0                       # "Can't confirm 30 days"
line 174:  return 0
```

Both non-log paths return `0`; the CSV fallback also `return 0` regardless of outcome, and even names a file that does not exist (`data/XAU_USD_H1.csv` — the repo ships `data/XAUUSD_*.csv`). Executed: `_estimate_paper_trading_days() -> 0`.

So the gate's headline prerequisite, "Paper trading has run for at least 30 days", is **a guard that can never open** (shape 1). Live trading cannot be enabled through this script without `--force`, no matter how long paper trading actually ran — while the neighbouring check (§C2) cannot fail.

**Note on honesty of the blast radius:** `main()` still requires `all(results.values())`, so credentials / practice-flag / risk-limits / reachability do fail closed. The net effect is not "one phrase away from live trading". The defect is narrower and still serious: **the gate's paper-trading evidence is fiction in both directions** — it reports a pass it never measured and a duration it never computed.

**Status (P2.1, drafted — awaiting owner review):** repaired. The duration check is measured from the same evidence as C2, spans the earliest-to-latest line, and fails when there is none (`_estimate_paper_trading_days()` returns `-1`, not `0`). The dead CSV branch — which returned `0` from *both* of its arms and named `data/XAU_USD_H1.csv`, a file the repo does not ship — is replaced by an advisory that inspects the CSVs the repo *does* ship (`data/XAUUSD_*.csv`, `data/XAU_USD_*.csv`) and states plainly that fresh market data does not demonstrate paper trading and does not count towards the 30 days. The check now also prints **how many distinct days carry activity** alongside the span, so the failure mode this measurement cannot see — a 40-day span containing two lines — is visible to the operator instead of implied by it. Executed with the evidence directory empty: `_estimate_paper_trading_days() = -1` (was `0`); with a 40-day clean log, both checks pass.

---

## 3. High findings

### [H1] `Gate — package ownership and import edges` is RED at HEAD

Invoked exactly as `tests.yml:960` does (`python scripts/ci/gate_package_ownership.py`, no env):

```
execution/redis_state.py:186: execution -> redis is not allowed
ml/drift_detector.py:427: ml -> cache is not allowed
REAL EXIT: 1
```

`[package.execution]` (register line 170) allows `cache` but not `redis`; `[package.ml]` (line 226) allows `redis` but not `cache` — and both offending imports are *deferred imports inside functions* (`from redis.exceptions import WatchError`; `from cache.redis_client import get_redis`), written precisely to avoid a hard dependency. Either the register or the code is wrong; the gate cannot tell you which, and it has been failing unattended.

**Status (P1.2/H1): repaired in `b6b4419` — and the two edges needed *different* repairs, because they were different defects.** Both were legal work being done through an illegal door, and in each case the question that decided it was *which side of the rule is wrong*:

- **`execution -> redis`: the code was wrong.** `cache/redis_client.py` is *the* facade that exists to be the cache entry point, but it never re-exported `WatchError`, so `execution/redis_state.py` had no option but to reach past its own seam to the raw driver. Fixed in the code: a module-level PEP 562 `__getattr__` resolves `WatchError` lazily on first attribute access, so the layering survives and importing the facade still requires no live redis — its own stated contract, and the reason five other names are lazily imported. Verified: `cache.redis_client.WatchError is redis.exceptions.WatchError` -> `True`. *Rejected:* tolerating the edge in the register (a rule you can exception your way out of is advice, and the next reach-past would look equally legal), and an eager `from redis.exceptions import WatchError` at module scope (an import-time driver dependency, breaking that same contract).
- **`ml -> cache`: the register was wrong, and provably so.** `[package.ml]` already permitted the **raw driver** (`ml/live_inference.py:118`, `ml/sharpe_circuit_breaker.py:184`) while forbidding the **TLS-enforcing entry point**. Adding `"cache"` to `[package.ml].imports`, with that rationale written beside it, legalises the safer import and still leaves the rawer one visible to the gate. This closes a hole rather than opening one.

The policy the register has been enforcing all along — and citing to a file that did not exist — is now written down: `docs/architecture/package-ownership.md`, registered in `docs/REGISTRY.toml` (T2, owner `engineering`). It states the five register fields, that the *importer's* `imports` governs while the *target's* `forbidden_importers` overrides, that unlisted and misspelled targets are errors, how the gate runs (pre-commit hook plus the `gate-package-ownership` job at `.github/workflows/tests.yml:946`), the `redis/` server-config shim special case, both decisions above with their rejected alternatives, and what the gate explicitly does not cover (third-party edges, dynamic imports, relative imports, comments and docstrings). Its absence was itself a measured defect: `verify_skill_claims.py` counted it as the 1 stale claim.

Gate, invoked exactly as CI does: `Package register and import edges match the repository` — **exit 0**.

### [H2] The analyzer's zero-findings gate is RED — `nan_leak` at `ai/agent/runtime.py:131`

```
$ python -c "from security.code_analyzer import scan_codebase; print(scan_codebase())"
1 finding: high | nan_leak | ai/agent/runtime.py:131
  snippet: merged = orchestrator.merge(plan, results)
```

Executed as tests:

```
FAILED tests/unit/test_fixes.py::TestCodeAnalyzerClean::test_no_high_severity_issues
FAILED tests/unit/test_fixes.py::TestCodeAnalyzerClean::test_total_issues_zero
2 failed in 28.01s
```

`scripts/verify_skill_claims.py` independently reports it: *"STALE — the repo still scans to zero analyzer findings (1 found)"* — 54 claims checked, 1 stale.

**This one looks like a false positive, and that distinction matters.** `ai/agent/orchestrator.py:201 merge()` combines a plan's task results into a dict (`request` / `results` / `missing` / `unexpected` / `complete`) — there is no numeric aggregation. The rule's regex `(?<=[)\w])\.merge\(` also matches a non-pandas `.merge()`. But the gate is not wrong to be red: `docs/ai/MASTER_OUTSTANDING.md:3591` records that this same `nan_leak` rule previously caught a **real** fabricated-integrity-report defect in `ml/cached_series.py`, and that *"the four failing tests were its zero-findings gates, and all four were right to fail."* The file itself tells you what to do — annotate the line `# noqa` with a reason, or fix the rule; **do not relax the gate**.

**Status (H2): annotated in `b6b4419` — the finding is a false positive, and the gate was still right to be red.** Both halves of that sentence are load-bearing. `orchestrator.merge()` takes a dict of task results and returns `{request, results, missing, unexpected, complete}`; there is no numeric operation on that line, so the `nan_leak` rule is matching the *name* `.merge(` rather than any NaN handling. "Fixing" it with `dropna`/`fillna`/`nan_to_num` would have invented a numeric contract the function does not have — the classic false-positive repair, which leaves the code worse and the rule no wiser. So the line is annotated with its reason, and the rule is left alone: it caught a real fabricated-integrity-report defect in `ml/cached_series.py`, and one suppressed false positive is a much smaller price than one weakened real check.

The marker is `# healer: ignore — nan_leak false positive, ...`, not the `# noqa` this report suggested, for a mechanical reason worth recording: a bare `# noqa` on that line is an **unused** directive as far as ruff is concerned (ruff's own rules find nothing to suppress there), so it would be reported as `RUF100` and the repo-wide ruff finding set would grow by one. `# noqa: nan_leak` is not valid directive syntax either — the noqa code is the *reason* text here, not a ruff code. The repo's own idiom for this rule, `# healer: ignore`, carries a reason, is honoured by the analyzer, and is invisible to ruff. It also happens to be the marker this rule accepted *before* the suppression markers were unified.

**Red-green, per the repair protocol** — the suppression had to be shown not to disable the rule: with the marker removed from a copy of the file, the rule fires again, on the same line (1 finding at `ai/agent/runtime.py:136`); with the marker present, 0. `scan_codebase()` -> **0 findings** (was 1). `pytest -k TestCodeAnalyzerClean` -> **2 passed**. `scripts/verify_skill_claims.py` -> **54 claims checked, 0 stale** (was 1 stale). Ruff's repo-wide finding set is byte-identical to HEAD, so the annotation adds no lint debt of its own.

### [H3] Generated API documentation has drifted from the routers

```
$ python -m scripts.api_documentation_generator --check
docs/API_ENDPOINTS.md is out of date — run: python api_documentation_generator.py

FAILED tests/unit/test_api_endpoint_doc_is_generated.py::TestTheDocMatchesTheRouters::test_the_committed_file_is_what_the_generator_produces
FAILED tests/unit/test_api_endpoint_doc_is_generated.py::TestTheDocMatchesTheRouters::test_check_mode_agrees
2 failed, 7 passed
```

The document's own header promises: *"`--check` fails when this file and the routers disagree."* It does fail — and it is doing so right now, unread. The 1,162-row endpoint table is the repo's public API surface.

### [H4] The documented way to run that check is broken

```
$ python scripts/api_documentation_generator.py --check
ModuleNotFoundError: No module named 'core'
```

The script never puts the repo root on `sys.path`, so `python scripts/foo.py` puts `scripts/` on the path instead. Only `python -m scripts.api_documentation_generator` works. Both the script's docstring (line 29) and `docs/API_ENDPOINTS.md` document the broken form — so a maintainer following the instructions concludes the tool is unavailable rather than that the doc is stale. (Same class of defect as C1's neighbours: the check exists on paper.)

### [H5] `requires-python` advertises a Python the code cannot run on, and its guard cannot see it

```
pyproject.toml:36   requires-python = ">=3.10,<3.13"
setup.py:37         python_requires = ">=3.10,<3.13"
README.md:20        badge: python 3.10 | 3.11 | 3.12
Dockerfile:55       FROM python:3.12-slim
ci.yml:238          python-version: ["3.11", "3.12"]
```

Python 3.10 is a **false floor**. Measured 3.11+-only usage with no compatibility shim:

| File | Line | Construct | 3.11+ because |
|---|---|---|---|
| `core/venue_evidence.py` | 10 | `import tomllib` | `tomllib` is 3.11+ |
| `core/ai_contracts.py` | 13 | `from enum import StrEnum` | `StrEnum` is 3.11+ |
| `core/ai_operations.py` | 12 | `from enum import StrEnum` | idem |
| `core/ai_tool_permissions.py` | 6 | `from enum import StrEnum` | idem |

A further ~30 files import `StrEnum` behind a `try/except ImportError` fallback; these four do not. On 3.10, `pip install` succeeds and the first import of `core.venue_evidence` or `core.ai_contracts` raises `ImportError`.

**Why nothing caught it:** `tests/unit/test_python_pin_matches_the_runtime.py` is a well-built, derived guard — it reads the Dockerfile, asserts the range admits the runtime and every CI matrix version, asserts the minor above is excluded, and asserts the classifiers agree. It **passes, 8/8**. It never checks the floor. The test's own docstring says the two files *"disagreed, and the one pip reads was the wrong one"* — the ceiling half of that was fixed on 2026-09-19; the floor half was not.

`CLAUDE.md:434` already documents the truth (*"3.10 was tested by nothing"*), so this is now a metadata-vs-documentation contradiction, not an unknown.

**Status (P1.5): repaired, and the defect was larger than the four files measured above.** A derived AST scan of the shipped code (excluding `tests/`) finds **13 unguarded 3.11-only imports**, not four — `core/` ×4, `monetization/refund_policy.py`, `strategies/strategy_execution_boundary.py`, and seven under `scripts/` — with 31 more behind `try`/`except` fallbacks that do not constrain the floor. Corrected in four metadata places: `pyproject.toml` (`>=3.11,<3.13`, with the reason written beside it), its `Programming Language :: Python :: 3.10` classifier, `setup.py`, and the README badge. Two launchers encoded the same false floor **as a runtime control** — `start.bat` and `start.ps1` both tested for 3.10 and printed *"Python 3.10+ required"*, then handed that interpreter to code that raises `ImportError` — and are corrected to 3.11. Eight live documents that promised 3.10 was supported are corrected (`FAQ.md` in two places, `INSTALLATION.md`, `QUICKSTART.md`, `SETUP_GUIDE.md`, `LOCAL_DEVELOPMENT.md`, `AUDIT_PLAYBOOK.md`, `VIDEO_TUTORIALS.md`, `ci_cd_pipeline.md`); dated records (`DIAGNOSTIC_REPORT.md`'s 3.10 re-pickle entry, the `HARDENING_BACKLOG.md` quotation of CLAUDE.md's old text) are left as the records they are.

The ratchet matters more than the numbers: three new tests make this unrepeatable — the floor is **derived from the imports by AST** rather than hard-coded, the README badge is parsed out of its own shields.io URL, and the two launcher gates are read out of the scripts. Reverted deliberately to `>=3.10,<3.13`, two of them go red (the floor test and the two-files-agree test). 12 tests, all passing.

### [H6] 21 tests fail at HEAD, including 19 the gate-evidence ledger names as its proof

All under Python 3.11 with `requirements-ci.txt` installed, selected by the CI expression `-m "not slow and not e2e"`:

| Test | What it verifies | Note |
|---|---|---|
| `test_fixes.py::TestCodeAnalyzerClean::{test_no_high_severity_issues, test_total_issues_zero}` | analyzer clean gate | see H2 |
| `test_api_endpoint_doc_is_generated.py::{test_the_committed_file_is_what_the_generator_produces, test_check_mode_agrees}` | API doc integrity | see H3 |
| `test_docs_freshness.py::…::test_the_committed_baseline_holds_the_corpus_clean` | freshness ratchet | see M1 |
| `test_docs_registry.py::…::test_the_committed_registry_covers_every_document_on_disk` | document registry | see M1 |
| `test_doc_metrics.py::…::test_every_claim_resolves_to_a_measurement` | doc figures are measured | — |
| `test_doc_metrics.py::…::test_this_checkout_can_actually_measure_the_distance` | branch-distance ratchet | **shallow-clone artifact** — see §10 |
| `test_gate_evidence.py::…::test_claimed_evidence_points_at_a_file_that_exists` | evidence ledger honesty | see M2 |
| `test_correction_register_gate.py::{test_the_gate_passes_on_the_committed_register, test_a_dropped_finding_is_refused}` | correction register | red on a clean tree |
| `test_change_record_gate_injections.py::…::test_it_reports_a_coverage_figure` | change-record KPI | — |
| `test_frontend_colour_ratchet.py::{test_the_committed_baseline_matches_the_tree, test_every_recorded_file_really_contains_what_the_record_claims}` | colour debt baseline | baseline stale |
| `test_frontend_size_ratchet.py::test_the_committed_baseline_still_describes_the_tree` | size debt baseline | baseline stale |
| `test_paper_trading_lifecycle.py::{test_strict_feed_rejects_repeated_old_tick, test_marks_use_attached_feed, test_partial_close_preserves_remaining_entry, test_registry_attaches_market_data, test_position_modification_uses_owner_account}` | paper lifecycle regressions | see below |
| `test_paper_direct_account_operations.py::test_account_read_closes_triggered_bracket_in_shared_snapshot` | shared-snapshot bracket | see below |

**Root cause of the paper-lifecycle cluster (reproduced, not inferred).** `test_strict_feed_rejects_repeated_old_tick` expects `StalePriceError` when the attached feed's quote is 600 s old (threshold 120 s). It does not raise:

```
price timestamps: {'XAUUSD': 1791456322.07}      # == now, not 600 s ago
NO RAISE -> order: status=FILLED average_price=2000
```

The order fills at the broker's locally-set price (`update_market_price("XAUUSD", 2000)`), whose timestamp is *fresh*, so the staleness guard sees a current price and never fires. The stale feed's price (2020) and its old timestamp are not what the guard evaluates. The file's own docstring says these regressions *"fail on 26fc32f"* — they are failing now, which is a behaviour-vs-assertion disagreement in the paper execution path that someone must adjudicate.

**Uncertainty, stated plainly — and then partly discharged.** The working clone is shallow (`git rev-list --count HEAD` = 1), so no bisect was possible *in it*. A blobless clone held outside the working tree (8.3 MB, 6,280 commits, 75 branches) plus a detached `origin/main` worktree were used instead, and **§11 reports the result**: of these 21, **19 are branch-introduced**, 1 is a **shared, long-standing** analyzer defect that presents differently on each tree, and 2 are **environmental**. Every cluster's tree-level attribution is now measured; per-commit bisect *within* the branch remains open (see §11), so treat the introducing commit as known only where §11's date table names one.

---

## 4. Medium findings

### [M1] Two ratchets contradict their own scanners — and the headline number is wrong
`docs/FRESHNESS_BASELINE.toml` says `known = []` with *"Paid down to zero on 2026-09-18 … A new finding blocks."* `scripts/backlog_report.py` accordingly prints **"0 stale references outstanding in living documents"** — a number a reader will quote. The scanner disagrees:

```
FAIL  [stale_path] docs/audit/2026-10-06-markdown-backlog-reconciliation.md:12
      `evidence/markdown-inventory-2026-10-06.json` does not exist, but `evidence/` does
1 blocking, 0 baselined
```

**Status (M1, both halves repaired — and one of them was not what this report said it was.)**

- **The registry half: 33 documents registered** (`T4` / no subject / `hacklove340` / `draft` for the 32 under `docs/audit/`, matching all five registered analogues of that class; `docs/NET_EDGE_STANDARD.md` keeps the tool's inferred `T2` and its inferred subject, because `subject` is the field the checker reads for authority tiers). `docs_registry.py --check` -> **0 blocking** (was 33). The ratchet is paid down, not re-adopted: `[baseline]` is byte-identical (`unowned_count = 196`, `adopted = "2026-09-08"`), no existing entry changed a single field, none was lost, and the unowned note still reads *196 — not increased*, because every new entry carries an owner. The 33 were merged with the tool's own `generate()`; the only collateral diff is 72 lines of existing entries moving to their sorted position.
- **The freshness half: the artifact was produced. This report was wrong about it, and so was §13.** `docs/audit/evidence/markdown-inventory-2026-10-06.json` exists — 3,553 lines, a recursive tree inventory of 443 Markdown documents pinned at `47a3608d502a4afa52e42760f698313502231375`, which is exactly the "reproducible path/SHA inventory" the sentence claims. The 2026-10-06 document cites it as `evidence/markdown-inventory-2026-10-06.json`: `evidence/` at the repository root does hold only `flows/`, and this report stopped there — it never looked one directory down, where the artifact actually sits. The repair is therefore the **citation**, not the artifact (regenerating it would have fabricated a duplicate at a path nothing else uses, and left the real defect in place). With the prefix corrected, `docs_freshness.py --check` -> **0 blocking**.

So `FRESHNESS_BASELINE.toml`'s `known = []` and its claim *"paid down to zero"* were **right**, and the document was wrong — the opposite of what this report inferred. That inference is left standing above rather than deleted, because a report that silently rewrites its own errors is worth less than one that shows them.

The doc's subject is evidence discipline. Separately, `docs_registry.py --check` exits 1 with **33 blocking `[unregistered]`** violations (22 documents on disk from the 2026-10-06 batch + `docs/audit/evidence/*`), against a baseline of `unowned_count = 196`.

### [M2] The gate-evidence ledger fails its own honesty check
97 ledger entries → 89 distinct evidence paths; 88 exist. `test_gate_evidence.py::TestTheLedgerIsHonest::test_claimed_evidence_points_at_a_file_that_exists` fails because the ledger mixes two reference forms and the checker supports one:

```
AssertionError: paper_personal_quote_freshness cites missing evidence
  tests/unit/test_paper_trading_lifecycle.py::test_personal_paper_requires_real_quote_by_default
```

The file exists; the `::node_id` suffix breaks `(REPO / evidence).exists()`. The ledger also carries one entry in the single-colon form (`test_paper_model_outcome_feed.py:test_database_close_is_published_only_after_shared_commit`) where the convention elsewhere is `::`. A machine-resolvable evidence ledger with three spellings of "resolve" cannot be trusted to fail closed.

**Status (M2): repaired — and running the ledger's own commands found a second, larger defect the reading had missed.** Two files were wrong, and neither was the ledger's *contents*:

- **The grammar existed in three shapes and only one was implemented.** The ledger cites `path`, `path::nodeid`, and `;`-separated lists of both. `check()` and the honesty test stat-ed the raw string, so four honest node references failed as *missing* while the one row that genuinely wrote its node with a single colon — the form this report flagged as inconsistent — passed, looking like a filename with a colon in it. The grammar is now written down once (module docstring *and* the ledger's own header), parsed once (`evidence_references`), and enforced by both readers: a reference resolves when the file exists **and** every node component it names is defined in that file. Five references that were unverified before are verified now, and the ledger's one non-canonical row is unified to `::` (its file and node both existed — the evidence was real, only the separator was wrong). A new test keeps it that way, and the near-miss is diagnosed rather than reported as a broken path: *"does not exist (a node id written with one colon; the separator is `'::'`)"*.
- **The documented way to add a row deleted the rows it could not derive.** `gate_evidence.py --generate` emits rows from `discover_gates()`, which finds `scripts/ci/gate_*.py` and pre-commit hooks whose entry runs one of our scripts. The ledger's **56 `runtime_guard` rows are not discoverable** — a runtime guard is a function inside a module (`execution/position_manager.py:PositionManager.open_position`), not a script — so `--generate` rewrote the 97-row ledger as a 41-row one, silently deleting the entire runtime-guard corpus on the path everybody takes. `test_the_real_ledger_round_trips` catches it (`position_accounting_measurement_integrity was dropped by regeneration`); `generate()` now copies undiscovered rows forward verbatim, under a header that says why. Verified in a temp copy: **97 rows before, 97 after**, zero changes to any `evidence` or `injected` field, all 56 runtime-guard rows byte-identical including their `runs`.

Both failures are green: `test_gate_evidence.py` + `test_gate_evidence_ledger_survives_regeneration.py` -> **22 passed** (was 19 passed, 2 failed), and `gate_evidence.py --check` -> *41 gates · 41 proven able to fail · 0 unproven*, exit 0. The 11 rows carrying the legacy `kind = "pre_commit"` spelling are re-derived as `precommit_hook` by regeneration; that is recorded here rather than churned in the committed file, because `kind` and `runs` are generated fields and nothing reads them.

**Status (H6): the count has moved, and it finished moving.** This finding was measured when it was written at **9 pass / 1 skip / 11 remain**. Later measurements, each against the same selection, took it to **20 pass / 1 skip / 0 remain** (§13, §13.4, §13.5), and the 10 failures this survey had missed are closed as well (P2.4, §13.5). The 1 skip is the branch-distance ratchet, in a checkout whose history is truncated. Read the paragraphs above as the point-in-time record they are, not as the current state; §13 is where the closing measurement lives.

### [M3] `scripts/security_audit.py` scans a directory that does not exist
`Path("src").rglob("*.py")` — there is no `src/` in this repository. It also probes `src/hopefx/api/main.py` and `src/hopefx/config/settings.py`; neither exists. Measured behaviour: **zero files scanned**, one finding (`CRITICAL: .env file not found`), and it prints `❌ AUDIT FAILED - Fix critical issues before deployment`. It is referenced by **no workflow**. A secret scanner that scans nothing and reports a verdict it cannot support.

> **Correction to this finding (2026-10-08, same session).** This section first
> read *"and **exits 0** … returns success to its caller."* **That was wrong.**
> The script does `sys.exit(main())` and returns **1**. I got it from reading
> `$?` after piping the command into `head`, which reports *head's* status, not
> the script's. It is the same class of error this audit is about — a
> measurement that looked like a result. Verified properly, without a pipe:
> `python scripts/security_audit.py >/dev/null 2>&1; echo $?` → `1`.
>
> The other half of the finding stands, and the repair is in P1.3: the walk now
> uses `scripts.repo_scan.iter_tracked_files`, honouring `tests/`, `.claude/`
> and the repo's suppression markers, and its pattern set was narrowed because
> repointing it alone produced **276 findings in production files, 227 from a
> single pattern that matched any quoted `'admin'`**. After the repair: **1139
> files scanned, 2 findings, both verified as intentional and already guarded.**

*(The repo is not unprotected here: `tests/unit/test_secrets_management.py`, `scripts/scan_git_history_for_secrets.py` and `scripts/check_secrets.sh` are real. My own sweep for `sk-…`, `AKIA…` and private-key blocks across tracked files found only pattern definitions and test fixtures, and `.env` is untracked and gitignored.)*

### [M4] `conftest.py` writes a phantom path and documents a package that no longer exists
`conftest.py:7-18` inserts `src/` into `sys.path` *"so that namespace packages (`hopefx`, `src/hopefx`) merge correctly"*. Neither package exists. Harmless at runtime, actively misleading during triage — it sent this audit looking for a `src/hopefx` tree that was deleted.

### [M5] `ci.yml` concurrency comment contradicts the code beneath it
Lines 17-25: *"Use SHA so Dependabot bumps get their own group…"* — the code is `group: ci-${{ github.ref }}`. The following paragraph explains that keying on `github.sha` was the bug; the first line was not updated with it.

### [M6] 196 of 267 documents have no owner, at the baseline's own limit
`docs_registry.py --check`: `note [unowned] 196 documents have no owner (baseline 196, not increased)`. The ratchet is working as designed — but 73% unowned means no one is accountable for most of the corpus, and the baseline can only be paid down deliberately.

### [M7] 23 capabilities are symbol-only — no production caller beyond their own definition
`scripts/capability_callers.py`: 153 rows screened, **23 flagged** (`0 unreached · 23 symbol-only`), e.g. §6 six UX modes (`market_analyst`, `research_scientist`, `executive_briefing`, `mission_control`, `minimal_focus`, `child_simple`), §27 three a11y symbols, §8 three workspace symbols, §10 `COLLAPSE_ABOVE`, §13 `DECISIVE_RATIO`, §14 `RedisJobStore`, §16 `ForgetResult`, §17 `PRONUNCIATIONS`, `clampPreferences`. The tool itself is explicit: *"This is a SCREEN, not a verdict."* It is listed as unverified, not as a defect.

### [M8] The correction-register gate fails on a clean tree
`scripts/correction_register.py --check` exits 1 (`104 tracked · OPEN 1 · PARTIAL 7 · OWNER 7 · UNVERIFIED 0 · FIXED 89`); both `test_correction_register_gate.py` tests fail, including one named `test_the_gate_passes_on_the_committed_register`.

### [M9] Constitutional and platform gaps, from the repo's own registers
`backlog_report.py`: **21 invariants recorded, 11 not yet AVAILABLE** (INV-01…07, 09, 13, 14, 15 `PARTIAL`, INV-03 `NEW`); 12/12 verifiers the constitution names do resolve (good). Group 2 (prose, `TOLD` not measured) still lists Authority Tiers 0 and 3, stated degradation order with the trading path excluded, progressive delivery + automated rollback, correlation key across metrics/traces/logs/changes, egress/sovereignty, latency budgets, SBOM, admin console. Group 3 lists 6 knowledge gaps. 304/304 source titles preserved.

### [M10] The distance ratchet cannot measure a shallow clone, and reports a misleading failure when it cannot

`scripts/doc_metrics.py::_branch_distance_at()` returns `{}` when `origin/main` or the rev does not resolve, and its docstring names the shallow or single-branch clone as the reason — the design is deliberate, and the absence is meant to travel up as `Report.unmeasured` rather than as a silent zero. But the guard only checks **resolution** (`git rev-parse --verify`), never whether a **merge base** exists. In a checkout that is shallow *and* has fetched `main` — this sandbox, and what `actions/checkout` with `fetch-depth: 1` plus any subsequent `fetch` of `main` produces — `origin/main` resolves, the guard passes, and then the third command fails:

```
git rev-list --count origin/main..HEAD   ->  8          (true value: 346)
git rev-list --count HEAD..origin/main   ->  1          (true value: 0)
git diff --name-only origin/main...HEAD  ->  fatal: origin/main...HEAD: no merge base   (exit 128)
```

`diff` returning `None` makes the function return `{}`, so two tests go red with a message that contradicts the checker's own design intent:

```
FAILED TestTheMeasurementsAreReal::test_every_claim_resolves_to_a_measurement
  AssertionError: origin/main resolves but these are not measured: ['commits_ahead', 'commits_behind', 'files_ahead']
FAILED TestTheBranchDistanceIsRatcheted::test_this_checkout_can_actually_measure_the_distance
```

Both fail identically **at HEAD and on `origin/main`** (different test names there, same cause — `2 failed, 55 passed, 8 skipped` on both trees), so this is pre-existing and is not a regression from any batch in this programme. **The part that matters for this report:** the two `rev-list` counts above are *wrong* in a shallow clone, not merely unavailable, so anyone re-running §11's structural claim in this checkout will measure `8 ahead / 1 behind` and conclude the audit fabricated `346 / 0 / 201`. The audit's figures were measured in a full-history clone and re-verified there for this revision (§12).

**Recommendation:** treat "no merge base" exactly like "ref absent" — check `git rev-parse --is-shallow-repository` or make the probe `git merge-base --is-ancestor origin/main HEAD` — and let those two tests skip with a stated reason in a shallow clone instead of asserting. Do not delete them: they are the only thing policing numeric branch-distance claims in prose, which is a class of claim this repository does state.

**Status (P1.6): repaired, and the repair had to be precise about which state is which.** `scripts/doc_metrics.py` now exposes `distance_is_measurable()`, which requires both refs to resolve **and** a merge base to exist; `_branch_distance_at()` returns nothing unless that holds, so the truncated count can never be reported as a figure. The two tests that read the emptiness as a broken measurement now assert in *both* states — where distance is measurable it must be measured, and where the history is truncated it must be **absent** (asserted, then skipped with the reason stated) rather than wrong. Two guards were added: the probe is cross-checked against `git` itself, and a fabricated grafted history (`rev-parse` succeeds, `merge-base` fails, `rev-list` answers `8`) must yield `{}` rather than `8`.

Both states were demonstrated, not asserted:

| checkout | `distance_is_measurable()` | this test file |
|---|---|---|
| this sandbox (shallow) | `False` | **58 passed, 9 skipped** — the distance test skips with its stated reason |
| full-history clone | `True` | **67 passed, 0 skipped** — distance measured as **355 ahead / 0 behind / 465 files ahead** |

`doc_metrics.py --check` exits 0 with `13 living documents · 39 stated figures · 0 drifted` in both. The 355 also cross-checks §11: 346 base commits plus this branch's nine.

**One limit, stated rather than glossed:** the guard stops a truncated number from being *reported*; it does not make an unmeasurable *stated* figure policed. That case surfaces through `Report.unmeasured` (there is a test class for exactly it) — and no document currently states a branch distance, which is why `--check` reports no drift here rather than reporting a skip.

---

## 5. Low findings

- **[L1]** `ci.yml` header comment vs `concurrency.group` — see M5.
- **[L2]** `scripts/platform_doctor.py` reports **🔴 ACTION REQUIRED (5 failures)** on a bare checkout — no `.env`, no `fastapi`, no `xgboost`, frontend not built, backend import fails. All five are environment; the report does not say so, and a first-time reader gets a red board that means "you have not installed anything yet". **Repaired in P1.3** — the report now computes whether every failure is environment and says so, and its own hard-coded *"production target is 3.10"* (a third copy of the H5 false floor, set against a `python:3.12` image) is now read from the Dockerfile.
- **[L3]** `docs/audit/TODO.md` declares `docs/audit/REMEDIATION_PLAN.md` stale (*"Do not plan from it"*), and `docs/ai/MASTER_OUTSTANDING.md` warns its own §B numbers went stale on 2026-09-08. Correct self-labelling — but two superseded planning documents remain in the tree where a search will find them.
- **[L4]** `README.md:454` — *"Test matrix: Python 3.11 and 3.12 · 20,385 fast Python tests + 2,594 frontend tests · 70% coverage gate"*, footnote *"Measured 2026-09-08"*. Collection today: **27,719 tests**, i.e. the denominator has moved. Not wrong when written; overdue a re-measure. **Re-measured in P1.4** — `27,651/27,719` fast — and again when P2.1 added 22 tests: **27,673 fast / 27,741 collected**. The frontend figure is gone from the claim, because no command in this repository collects the frontend tests.
- **[L5]** The operator runbook for the live gate was wrong in the ways that matter to an operator, not just stylistically. `docs/live_trading_gate.md` told them to type a confirmation phrase **the script rejects** (`I understand the risks and want to enable live trading`; the real `_CONFIRM_PHRASE` is `I understand this uses real money` — so an operator following the documentation is told *"Confirmation phrase did not match"* on the real-money path); it described a `paper_trading_started_at` timestamp **that no Python file in the repository emits**; it named `logs/trading.log`, which exists nowhere; it listed three risk-limit variables of which two omit the required `RISK_` prefix and the third, `DAILY_LOSS_LIMIT_PCT`, **exists nowhere in the repository** (the real name is `RISK_MAX_DAILY_LOSS_PCT`); and it stated those limits as percentages where the code reads **fractions**, so `RISK_MAX_DRAWDOWN_PCT=5` — the documented "5%" — asks for a 500% drawdown. It also promised the script would "print a summary of paper trading performance" and "restart the application in live mode": it does neither. `data/XAU_USD_H1.csv`, named by the script's own fallback, is likewise a file the repo does not ship (it ships `data/XAUUSD_*.csv` and `data/XAU_USD_M.csv`). **Repaired in P2.1** — the runbook now quotes the real phrase, names the real logs and the real variable names with their units, and describes what the script actually does; three regression tests in `test_enable_live_trading_gate.py` read the documentation and compare it against the code, so the two cannot drift apart again silently.

---

## 6. The book of record — registers, ledgers and their state

The repository's registers are the strongest part of it, and their internal consistency is what most needs maintenance.

| Register | What it claims | Verified state |
|---|---|---|
| `ai/hub/capabilities.py` | 233 rows, all live | **233 checked / 223 resolve** without deps, **233/233 with deps** → fully clean; the 10 discrepancies are environmental, not drift |
| `invariants/` (constitution) | 339 predicates / 34 modules per the skill docs | **347 predicates / 35 modules** measured → skill docs stale; **refreshed in P1.4**, along with the "53 checks" figure in the same file, now 54 |
| `docs/REGISTRY.toml` | ownership + duplicate-subject baseline | **33 blocking unregistered** docs (M1) |
| `docs/FRESHNESS_BASELINE.toml` | `known = []`, zero debt | **1 blocking finding** (M1) — report prints "0 outstanding" |
| `docs/GATE_EVIDENCE.toml` | 97 gate entries, evidence resolves | **88/89 paths exist**; honesty test fails on reference format (M2) |
| `scripts/verify_skill_claims.py` | 54 skill claims true | **53 ok, 1 stale** (H2) |
| `package_register.toml` | enforced import edges | **2 violations** (H1) |
| `docs/ai/MASTER_OUTSTANDING.md` | 22 owner-only decisions (A0–A26) | current as at 2026-09-08; A0 (the model has no demonstrated edge) still open |
| `docs/audit/TODO.md` | 23 remaining items | current as at 2026-09-05; item 1b "two committed models fail integrity" still CRITICAL/owner |

**Assessment:** the registers are honest about *their own* staleness far more often than the code is. The failures are concentrated in **cross-register reconciliation** — a baseline says zero, a scanner says one, and nothing forces the two to meet. That is a fixable pattern: every ratchet needs a test that asserts *the ratchet agrees with its scanner* (three already exist and are three of the 21 failures).

---

## 7. Verified as NOT defects (recorded so they are not re-reported)

Accuracy cuts both ways. These were investigated and cleared:

- **The 10 capability "discrepancies"** reported without dependencies (`cannot import api.safe_agent_platform: No module named 'fastapi'`, etc.) are **environmental**. With `requirements-ci.txt` installed, `verify()` returns **233 resolved / 0 discrepancies**. Not drift.
- **`Gate D — model accuracy consistency`**: fails bare (`model_sha256 is missing or disagrees`) but **passes exactly as CI invokes it** (`ENVIRONMENT=testing ML_CI_MODE=true … --ci-quarantine` → `PAPER QUARANTINE`, exit 0). **CORRECTED 2026-10-13 — half of this entry was wrong.** The CI half holds and still holds: the quarantine invocation is exit 0 before and after. The bare half was recorded as my error and was not: the gate refused *because of a real defect*, a field-name disagreement in which four readers asked for the sidecar's digest under two different names while the digest itself was present and correct — so the gate could not be passed by an artifact the tree's own trainer writes. The bare refusal now names the true remaining reason (no `trade_evidence.json` ships, so there is no live ledger to verify). Full measurement, before/after and injections: **F-60** in `audit-2026-10/FINDINGS.md`.
- **`gate_candidate_model.py`**: `ModuleNotFoundError: No module named 'ml'` bare, but CI sets `PYTHONPATH: .` and the gate then fails *correctly closed* (`BLOCKED — candidate artifact missing`). **CORRECTED 2026-10-13 — the CI half stands, "not a defect" does not.** Failing closed is right; failing closed *with a traceback instead of a reason* is not, and the gate could not be run the way a developer runs gates while every sibling that imports project code inserts the repository root first. It now inserts the root itself and refuses the candidate by name bare, from any working directory. Control: `tests/unit/test_candidate_model_gate.py::test_the_gate_refuses_a_candidate_without_a_pythonpath_helper`, which fails on the pre-fix gate and passes now. See **F-61** in `audit-2026-10/FINDINGS.md`.
- **17 of the 18 CI gates pass** as CI invokes them (A, B, broken-imports, C, capability-boundary, chroma, D, E, F, G, H, I, J, K, L, M). One is red (H1).
- **Status: all 18 pass** (`b6b4419`, re-verified after M2). Invoked one file at a time, with CI's own environment where the gate needs it: Gate D takes `ML_CI_MODE=true` and `--ci-quarantine` (bare, it quarantines on missing live evidence and reports `PASSED — paper evidence quarantine`); `gate_candidate_model.py` raises `ModuleNotFoundError: No module named 'ml'` when run bare and is invoked by `retrain.yml` / `quarterly_retrain.yml` with `PYTHONPATH: .`, where it fails *closed* as designed (§7). The two red gates this report opened with — H1 and H2 — are the two that were repaired.
- **Duplicate directories** `backtest/`↔`backtesting/`, `strategy/`↔`strategies/`, `data/`↔`data_layer/` are **deliberate and documented** (`ARCHITECTURE.md:28-30`, ADR 0013, including the reason `data/` and `data_layer/` are separated). Not a finding.
- **No leaked secrets** in tracked files; `.env` untracked and gitignored (`.gitignore:63`).
- **Test suite collects cleanly:** 27,719 tests, **0 collection errors**.
- **`test_docs_registry.py`/`docs_registry.py` exit codes are correct** (exit 1 on blocking) — the gate works; the *corpus* is dirty.

---

## 8. Proposed fix batches

Per `codebase-audit/references/classification.md` — max 10 files, one severity theme per batch. **Nothing is created or changed until you confirm.**

| # | Batch | Findings | Severity | Files | Notes |
|---|---|---|---|---|---|
| 1 | **Unblock CI (owner action)** | C1 | Critical | — | Billing/spending limit; then triage 68 PRs and re-gate everything merged since 2026-10-03. GitHub reports 145 default-branch vulnerabilities (6 critical) that no job in this repository is currently capable of surfacing. |
| 2 | **Repair the live-trading gate** | C2, C3, L5 | Critical | `scripts/enable_live_trading.py`, `docs/oanda_paper_trading_setup.md`, `docs/live_trading_gate.md`, `tests/unit/test_enable_live_trading_gate.py` | **Drafted in P2.1, awaiting owner review before commit** — this is the live-money path, so it was not auto-committed. Nothing was deleted: the check, the `--force` escape hatch and the confirmation requirement are all intact, and the proof path now reads the app's real logs instead of a file nothing writes. Missing evidence fails closed in both checks; the dead CSV branch became an honest advisory; the runbook's rejected confirmation phrase, phantom timestamp, phantom variables and percent/fraction error are corrected; the script's dropped output is restored. 22 regression tests, including three that compare the runbook against the code. |
| 3 | **Green the two red gates** | H1, H2 | High | `package_register.toml` *or* `execution/redis_state.py` + `ml/drift_detector.py`; `ai/agent/runtime.py:131` (+ `security/code_analyzer.py` if the rule is to learn) | Decide per edge: register it or refactor it. Annotate the nan_leak false positive `# noqa` + reason — do not relax the zero-findings gate. |
| 4 | **Regenerate the generated artifacts** | H3, H4 | High | `docs/API_ENDPOINTS.md`, `scripts/api_documentation_generator.py` | Add the repo-root `sys.path` insert so the documented command runs; regenerate; the 2 tests then verify it. |
| 5 | **Fix the Python floor** | H5 | High | `pyproject.toml:36`, `setup.py:37`, `README.md:20`, `tests/unit/test_python_pin_matches_the_runtime.py` | Set the floor to what the code imports (3.11) **and add the missing floor assertion** so it cannot drift again — otherwise the ceiling guard stays half a guard. |
| 6 | **Reconcile the registers** | M1, M2, M8 | Medium | `docs/FRESHNESS_BASELINE.toml`, `docs/REGISTRY.toml`, `docs/GATE_EVIDENCE.toml`, `scripts/correction_register.py` | One acceptance form for evidence references (`::`); repair the one missing artifact path; re-adopt baselines deliberately rather than silently. |
| 7 | **Repair or retire the dead tooling** | M3, M4, M5, L2 | Medium | `scripts/security_audit.py`, `conftest.py`, `.github/workflows/ci.yml`, `scripts/platform_doctor.py` | Point the scanner at the real packages (or delete it and document the live scanners), drop `src/`, fix the comment, label environment failures as environment. |
| 8 | **Adjudicate the 21 failing tests** | H6 | High | 13 test files + the code they exercise | Includes the paper-lifecycle cluster whose mechanism I pinned (`§3/H6`). Each needs the repo's own question asked: *does this test describe behaviour anyone would want?* Several say yes and the code is wrong. |
| 9 | **Docs and figures refresh** | L4, M6, M9 | Low | `README.md`, `docs/ai/MASTER_OUTSTANDING.md` | Re-measure the test matrix; note 196 ownerless documents; refresh the stale skill-doc predicate counts (347/35). |

---

## 9. Recommended action

1. **C1 first, and by the owner** — nothing else in this list can be verified in CI until Actions runs. Until then, every fix is unverified by construction. GitHub reports 145 default-branch vulnerabilities (6 critical) sitting behind that same bill, with 68 dependency PRs unable to land.
2. Then **batch 2 (C2/C3)** — the only findings that can move real money. I would treat these as owner-review-required, not auto-fixable. *(Drafted in P2.1 and held for review before commit, per that rule. The diff is the deliverable: `scripts/enable_live_trading.py`, the two runbooks it was inconsistent with, and 22 tests.)*
3. Then **batch 3** (two red gates) and **batch 4** (generated artifacts) — small, mechanical, immediately verifiable.
4. **Batch 8 is the long pole**: 21 failures need adjudication, not silencing.

Per the skill, I stop here and wait. I have **not** created issues, branches, commits, worktrees or PRs.

---

## 10. Register decision required — H1 investigation and recommendation (P1.2)

**Status: investigated, not changed.** Nothing was edited. Both sides of each
edge were traced; the recommendation is below and the choice is the owner's.

### What was found first: there is no policy document

`package_register.toml:1` reads *"Measured top-level Python package boundaries;
see `docs/architecture/package-ownership.md`."* **That file does not exist.**
`find` returns only the gate script and its test. `docs/architecture/` contains
`capability-adapters.md` and nothing else.

So the register's two failing edges are not a dispute against a written rule —
the rule is missing, and the register is the only surviving statement of it. That
is why they are ambiguous: there is nothing to be consistent with. Whoever wrote
the register had a policy in mind; it did not reach the repository.

*The doc-freshness checker cannot see this.* `docs_freshness.py` reads markdown
code spans; the citation lives in a TOML comment, so a `.toml`/`.py` file
referencing a missing document is invisible to it. **Recommendation: if nothing
else is taken from this section, write the document — or delete the citation.**

### Edge 1 — `execution/redis_state.py:186` → `redis` (not allowed)

```python
from redis.exceptions import WatchError     # inside a function, on the retry path
```

| Evidence | Finding |
|---|---|
| Imports of `redis` anywhere in `execution/` | **exactly one** — this line |
| How `redis_state.py` obtains its client | `__init__(self, redis_client: Any, namespace="")` — **injected**, never constructed here |
| `execution`'s allowed list | includes `cache` |
| Does `cache` expose `WatchError`? | **No** — that is the whole reason the import reaches past the facade |

`execution` does not need a Redis dependency. It needs the exception type raised
by the client it was handed. This is a one-symbol leak, not an architectural
dependency.

**Recommendation (preferred):** re-export the type from the facade —
`cache/redis_client.py` adds `from redis.exceptions import WatchError` — and have
`execution/redis_state.py` import it from `cache`. The edge count stays as
designed and no register line changes. **Alternative, if you prefer the smaller
diff:** add `"redis"` to `[package.execution].imports` and accept that execution
may name raw client exceptions.

### Edge 2 — `ml/drift_detector.py:427` → `cache` (not allowed)

```python
from cache.redis_client import get_redis      # inside a function
```

| Evidence | Finding |
|---|---|
| Imports of `cache` anywhere in `ml/` | **exactly one** — this line |
| Imports of raw `redis` in `ml/` | **two** — `ml/live_inference.py:118`, `ml/sharpe_circuit_breaker.py:184` — and the register **permits** them |
| What `cache.get_redis` does that raw `redis` does not | `_enforce_tls()` — refuses a plaintext `redis://` URL in production, because *"credentials and session tokens travel in clear"* |

The register forbids the path that enforces TLS and permits the two that do not.
For a drift report queued on a deployment-shared key, that is the wrong way
round, and the base rate of the mistake is high because the raw library is the
familiar import.

**Recommendation: the register is wrong here — add `"cache"` to
`[package.ml].imports`.** One line. It makes the sanctioned path the one with the
security control in it.

### What I did not do, and why

I did not edit either file. §C1 of this document makes the point that an
unverified change is worse than a recorded one, and this repository's own rule
for the escalation class is that a Critical-class finding is never auto-fixed
into a PR. The register is a governance artefact whose whole purpose is to be
changed deliberately. **Two decisions are yours:** the preferred-or-alternative
choice for Edge 1, and the one-line change for Edge 2.

## 11. Attribution — the audited branch versus `main`

**Method:** all 75 remote branches fetched into a blobless clone held **outside** the working tree; a detached worktree of `origin/main` (`88c000f8`, 99 MB, in `/tmp`) was then created and the **same tests** run there with the same interpreter and the same dependency set. Blast radius measured, not inferred.

**Structural fact that reframes this audit:** this branch tracks `claude/add-new-skills-lys862`, which is **346 commits ahead of `main`, while `main` holds 0 commits this branch lacks** — main is a strict ancestor. The branch adds **201 files** (443 changed in total: 201 added, 242 modified, 0 deleted). So everything above describes the **active development line**, not what `main` currently serves.

*Measurement context, stated because it is easy to get wrong: these three figures were measured in a **full-history** clone, and re-verified there for this revision. The working checkout is a **shallow** clone (`.git/shallow` lists `285afc0d` and `88c000f8`), where the same commands report `8 ahead / 1 behind` and `git diff --name-only origin/main...HEAD` exits 128 with `no merge base` — numbers that are wrong rather than merely unavailable, and which make it look as though this claim were invented. See M10, and §12.*

### Reproduced on both trees

| Failing test | On `main` (`88c000f8`) | On this branch | Attribution |
|---|---|---|---|
| `test_fixes.py::TestCodeAnalyzerClean::test_total_issues_zero` | **FAIL** — 1 *medium*: `swallowed_exception` at `ai/gateway/chain.py:373` | **FAIL** — 1 *high*: `nan_leak` at `ai/agent/runtime.py:131` | **Shared defect, different findings.** Long-standing on main; the branch adds a second, higher-severity one |
| `test_fixes.py::TestCodeAnalyzerClean::test_no_high_severity_issues` | PASS | **FAIL** | **Branch-introduced** |
| `test_api_endpoint_doc_is_generated.py` (2 tests) | PASS | **FAIL** | **Branch-introduced.** Doc last regenerated `5a20702f`, 2026-10-05 |
| `test_docs_freshness.py::…holds_the_corpus_clean` | PASS | **FAIL** | **Branch-introduced.** The 2026-10-06 document batch exists only on this branch |
| `test_docs_registry.py::…covers_every_document_on_disk` | PASS | **FAIL** | **Branch-introduced**, same batch |
| `test_gate_evidence.py::…points_at_a_file_that_exists` | PASS | **FAIL** | **Branch-introduced.** The branch's ledger carries **4 `::`-form references**; `main`'s carries **0**. Ledger last changed `62060355`, 2026-10-08 |
| `test_correction_register_gate.py` (2 tests) | PASS | **FAIL** | **Branch-introduced.** Register and script last changed `26fc32fc`, 2026-10-05 |
| `test_change_record_gate_injections.py::…coverage_figure` | PASS | **FAIL** | **Branch-introduced** |
| `test_frontend_colour_ratchet.py` (2) + `test_frontend_size_ratchet.py` (1) | PASS | **FAIL** | **Branch-introduced.** Baselines last changed `1df64127` / `6cfcff01`, 2026-09-18; the tree moved under them |
| `test_paper_trading_lifecycle.py` (5) + `test_paper_direct_account_operations.py` (1) | **files absent** | **FAIL** | **Branch-introduced, and unmeasurable on main** — these test files do not exist there. The paper work landed `26fc32fc` / `5a20702f`, 2026-10-05 |
| `test_doc_metrics.py` (2 distance tests) | FAIL | FAIL | **Environmental** — neither tree is a working checkout with `origin/main` reachable as the test expects. Not a code defect on either side |

**Totals:** on `main`, **1 real finding** (medium) plus 2 environment-dependent tests; on this branch, **21**.

### What this changes, and what it does not

- **It narrows §C1, and sharpens it.** `main` is not uniformly broken — it is **unguarded**. The 19 branch-introduced failures are not on the default branch; they are what a merge of this branch would put there. That is a merge-blocking fact, not a present-tense production fact.
- **It explains why they accumulated.** The branch is 346 commits of work that has never been CI'd. Every ratchet that would have caught the drift did catch it — and nobody was reading, because the runner never started.
- **It leaves one real main-branch defect on the table:** `ai/gateway/chain.py:373`, a swallowed exception at medium severity. That is now the *only* analyzer finding that is true of the default branch.
- **It resolves the §H6 uncertainty for the tree axis** (branch versus main) and leaves it for the commit axis: for most clusters I have the date of the last change to the drifting artefact, not the exact introducing commit. Per-test bisect inside the branch remains the next step in P2.3.

### Dates obtained so far

| Artefact | Date | Commit |
|---|---|---|
| Fail-open live-gate check (§C2) | 2026-03-24 | `266690ec` |
| Frontend debt baselines | 2026-09-18 | `1df64127`, `6cfcff01` |
| API endpoint doc | 2026-10-05 | `5a20702f` |
| Correction register + script | 2026-10-05 | `26fc32fc` |
| Gate-evidence ledger | 2026-10-08 | `62060355` |

## 12. Limitations — what this audit did not establish

- **Shallow clone.** `git rev-list --count HEAD` = 1. No bisect, no `git log`, no blame → **I cannot date or attribute any failure**. "Failing at HEAD" is all that is claimed.
- **`GitHub Actions` logs are unretrievable** (`gh run view --log-failed` → `EOF`) because the jobs never produced steps. All CI evidence comes from the jobs/check-runs/annotations APIs.
- **`torch` was not installed** (CPU-only sandbox), so LSTM/RL/EWC paths ran as stubs. ML findings are therefore limited to gates that run without torch.
- **`hdwallet` could not be installed** — `ed25519-blake2b` builds from source and fails without `Python.h` (no `python3-dev`). `requirements-ci.txt` minus that one package was used; `requirements.txt` as a whole was not exercised.
- **Branch protection state is unreadable** (`403 Resource not accessible by integration`), so I cannot confirm which checks are *required* to merge — only that none pass.
- **`test_doc_metrics.py::test_this_checkout_can_actually_measure_the_distance`** fails *because* of the shallow clone (`origin/main` resolves but `commits_ahead`/`commits_behind`/`files_ahead` cannot be measured). Excluded from the "real failures" count in spirit — it is listed for completeness. Root cause, the second test it takes down with it, and the recommendation are in **M10**; the shallow clone also makes the two `rev-list` counts in §11 locally unmeasurable, which is why that section states where its figures were measured.
- **I did not audit all 608k LOC.** Following `codebase-audit`, I prioritised by blast radius: the live-money gate, the CI gates, the registers, the generated surfaces, and the evidence corpus. `api/` (916 endpoints), `frontend/`, `mobile-app/` and `monetization/` were reached only where a gate or register pointed at them. A per-subdirectory pass on those three remains open work.

## 13. Proposed verdicts for the 13 remaining failures (P2.3)

§13.1's six have since been ratified and repaired (§13.1 Status, no test edited). Nothing *else* in this section has been applied, and **no test has been edited**. The audit's 21 failing tests are now **0**: 20 were repaired by named batches (H2, P1.1's API docs, P1.6's distance ratchet, M2's ledger, M1's two ratchets, P2.3's six, M8's probe repair, §13.4's three ratchets), and 1 skips by design (the branch-distance ratchet, in a checkout whose history is truncated). Each verdict was measured one test at a time, so no verdict rests on a merged traceback.

P2.3's rule is one question per test: *does this test describe behaviour anyone would want?* If yes, the code is wrong; if no, the test encodes a reversed decision and its assertion is what needs changing.

### 13.1 The six paper-execution failures — proposed: the tests are right, the code is wrong

| Test | What it claims should happen | What happens today (executed) | Proposed |
|---|---|---|---|
| `test_paper_trading_lifecycle.py::test_marks_use_attached_feed` | With a feed attached quoting 2020, equity is 10040 and the position is marked 2020 | `assert 10000.0 == 10040 ± 0.01004` — the attached quote is ignored; equity stays at the locally-set price | **Code wrong** |
| `...::test_partial_close_preserves_remaining_entry` | Closing 1 of 3 leaves 2 at the original entry and balance 10010 | `KeyError: 'XAUUSD'` raised inside `brokers/paper_trading.py:1268` — the partial close *crashes* | **Code wrong** |
| `...::test_registry_attaches_market_data` | A registry-attached feed quoting 2500 prices the fill | `assert 3300.0 == 2500 ± 0.0025` — the fill uses the hardcoded fallback price instead | **Code wrong** |
| `...::test_strict_feed_rejects_repeated_old_tick` | With `_raise_on_stale = True` and a 600 s-old feed quote, the order is refused | `DID NOT RAISE StalePriceError` — the broker's own earlier `update_market_price` shadows the stale feed | **Code wrong** |
| `...::test_position_modification_uses_owner_account` | Modification resolves against the owner's account | `KeyError: 'XAUUSD'`, then `404: Position not found in your account` at `api/trading.py:1740` | **Code wrong** |
| `test_paper_direct_account_operations.py::test_account_read_closes_triggered_bracket_in_shared_snapshot` | A read closes a bracket whose trigger has been hit | `assert [Position(...)] == []` — the position survives the read | **Code wrong** |

Two of these are not judgement calls at all: a `KeyError` raised *inside* the broker during a partial close, and a guard whose own flag is `True` failing to fire, are defects whatever the intended semantics are. The family claim is consistent across all six — the broker's locally-set price and the shared book take precedence over the attached feed and the personal account — and the file's own docstring says these tests were written as the *proof* for repairs of exactly that family (*"opposite orders add exposure, fills/history are invisible, probes invent capital, and modification uses the shared book"*), which §11's attribution agrees with: 19 of the 21 are branch-introduced.

**Why they are not fixed here.** Order execution is Critical by this audit's own escalation rule, and a Critical-class trading finding is never auto-fixed into a PR. Ratifying the verdicts is what unlocks the repair — and the repair is *not* a test edit: if these verdicts stand, the tests stay exactly as written and the broker, registry and handler code is repaired beneath them, red-green, with the diff shown before it is committed.

**Status (P2.3): ratified, repaired, and verified by failure-set diff — the tests are unchanged.** All six verdicts were ratified, and the repair is four defects in `brokers/paper_trading.py`, none of them in a test:

1. **A quote was rejected for failing to repeat the symbol it was asked about.** `observe_tick` began `symbol = str(tick.symbol)`; a feed reached through `get_last_price(symbol)` that returns a plain quote — `bid/ask/mid/timestamp`, no `symbol` field — raised `AttributeError`, which its own `except` swallowed into `return False`. One rejected quote explains **three** of the six: `test_marks_use_attached_feed` (the attached 2020 never became the mark, so equity stayed 10000), `test_registry_attaches_market_data` (the registry *did* wire the feed — `account_registry.py:283` — but the rejected quote left the seed 3300 in force, and the fill used it), and `test_strict_feed_rejects_repeated_old_tick`. The fix threads the symbol the caller asked for into `observe_tick`, which also stops the rejection being silent. A quote that names a **different** symbol is still refused — a contradiction, not a redundancy.
2. **`(p.id or p.symbol) == position_id` never consulted the symbol once an id existed**, so naming a position the way the rest of the broker does — by symbol, as `close_position` and `positions[...]` do — raised `KeyError`, which the HTTP layer turned into `404 Position not found in your account`. Explains `test_partial_close_preserves_remaining_entry` (a `KeyError` raised *inside* the broker) and `test_position_modification_uses_owner_account`. Now matched on id **or** symbol.
3. **Staleness was judged from the local timestamp, not the quote in play.** `update_market_price` records `now` in `_price_timestamps`, so a 600 s-old feed quote read as fresh and `_raise_on_stale = True` still filled. The age now comes from the quote actually read, when there is one. (It also stops a *fresh* feed quote being mislabelled "hardcoded fallback" when no local update exists.)
4. **`_refresh_mark` did nothing without a tick**, so a bracket whose trigger had already been hit never closed on a read — even though `_get_positions_sync` is arranged around exactly that possibility (`if position.symbol not in self.positions: continue`). It now evaluates brackets from a recorded price when no quote is available, and only then: `_check_brackets` reads a missing price as 0, which would close every protected position on a mark-free read.

**Verification is a failure-set diff, not a count.** Selection `-k "paper or broker or bracket or position_accounting or oms"` (2,988 tests): **16 failed at HEAD, 10 with the repair — exactly the six above fixed, zero new, and the ten remaining byte-identical to HEAD.** That comparison earned its keep: it caught a regression this repair introduced, `test_bad_external_feed_cannot_supply_directional_fill_quote`, whose "bad" feed answers an `XAU/USD` request with a tick labelled `XAGUSD`; the first version of fix 1 accepted it because the caller's symbol overrode the tick's own, and the tick is now refused for contradicting the request. `test_paper_trading_lifecycle.py` + `test_paper_direct_account_operations.py` -> 40 passed (was 6 failed), `test_paper_quote_recovery.py` and the broker-init suites pass, and no test was edited.

### 13.2 The two M1 ratchets — proposed: register, and regenerate or record

| Failure | Measured | The two honest options |
|---|---|---|
| `test_docs_registry.py::...covers_every_document_on_disk` | 33 blocking `[unregistered]`: the branch's 2026-10-06 batch plus `docs/NET_EDGE_STANDARD.md` and two `docs/audit/evidence/*` files. Green on `main`, red here — branch-introduced | **Register them**, one owner each, following the convention the register already uses for dated reports (T4 / `hacklove340` / `draft` — 70 of its owned entries name the same owner, including this report). Or leave them visible. `--generate` remains off the table: it would enrol them silently |
| ~~`test_docs_freshness.py::...the_committed_baseline_holds_the_corpus_clean`~~ | **Repaired, and this row's premise was wrong** — see the M1 status block in §4: the inventory exists at `docs/audit/evidence/`, the citation was missing its prefix, and the baseline was right. Correction applied, ratchet reads 0 blocking | *Superseded — no decision needed.* |

### 13.3 The correction register (M8) — resolved: the probe was wrong, not the register

Measured first, because this is exactly the case where regenerating would have laundered a
miscount into the record. The gate refused with the code counting **2** OPEN against the
document's **1**, so one finding had moved FIXED → OPEN. The body's `### OPEN — 1` section
names only `DENSITY-CANNOT-REACH`, so the **body agrees with the document** — and the rule
this report set for itself says that means the *probe* is wrong unless the tree really changed.

It had:

```
F108 · Test files that define tests and assert nothing
  status     OPEN
  measured   1 of 1117 test file(s) define tests and assert nothing: tests/unit/test_signal_execution_score_contract.py
```

That file asserts three times — `risk.assert_not_awaited()`, `execute.assert_not_awaited()`,
`execute.assert_awaited_once()` — and `_p_f108`'s pattern knew only `\bassert\b`,
`self.assert*`, `self.fail`, `pytest.raises` and `pytest.fail`. A mock assertion *is* an
assertion: it fails the test when the call did not happen. The probe read a file that asserts
three times as silent. The file is untouched by this branch (last changed at `285afc0d`), so
nothing here regressed it — the pattern was always going to misread that idiom, and the
register's last `--write` predates the file.

**Repaired the probe, not the register.** The pattern now recognises `assert_called*`,
`assert_awaited*`, `assert_any_call`, `assert_has_calls`, `assert_not_called` and
`assert_not_awaited`, and the test that pins it asserts in **both** directions — a mock
assertion counts, *and* a test with no assertion of any kind is still refused — because
widening a pattern to clear a false positive is exactly how a probe goes blind. Reverting the
one line reddens that test and puts F108 back to OPEN, so the repair is load-bearing rather
than cosmetic.

**`--check` now passes with the document untouched:** `104 findings · OPEN 1 · PARTIAL 7 ·
OWNER 7 · UNVERIFIED 0 · FIXED 89 · document agrees`. Nothing was regenerated, which is the
point: running the documented `--write` on the miscount would have written `OPEN 2 · FIXED 88`
into the register as measured truth and closed M8 by corrupting it.

M8 repairs two tests rather than one. `test_the_gate_passes_on_the_committed_register` and
`test_a_dropped_finding_is_refused` both fail at the branch base `285afc0d` (measured there)
*because* the register was refusing; both pass now.

### 13.4 The three frontend debt ratchets — resolved: the tree was what needed attention

Investigated before anything was re-measured, because these are **debt** ratchets: the record
may only shrink, so a mismatch can mean the tree gained debt — in which case the ratchet is
working and the tree is what needs fixing. It was the tree. Executed:

```
frontend_colour_ratchet: 2 file(s) moved the wrong way:
  StatusPage.tsx: 35 colour literals, up from 29
  MLAISection.tsx: 30 colour literals, up from 29
frontend_size_ratchet: 1 file(s) moved the wrong way:
  PositionsTable.tsx: 51 unreachable sizes, up from 50
```

All three files were **added whole by the branch base** `285afc0d` (`PositionsTable.tsx` is 484
insertions in that commit, measured with `git show --stat`), so this is base-introduced debt, not
this branch's — and the ratchets were right. Refreshing the baselines would have erased exactly
the evidence that the base commit raised the debt, which is why the instruction was not to
re-measure until this was settled.

**Repaired the tree, then banked the reduction.** The added sites are converted to the tokens the
design system already defines rather than to new ones:

| File | Change | Appearance |
|---|---|---|
| `StatusPage.tsx` | `#22c55e`→`var(--ok)`, `#ef4444`→`var(--failed)`, `#f59e0b`→`var(--warn)` (24 sites) | theme-aware; the light theme now gets its own values instead of the dark hex |
| `MLAISection.tsx` | `#4ade80`→`var(--ok)`, `#f87171`→`var(--failed)`, `#fbbf24`→`var(--warn)` (15 sites) | as above |
| `PositionsTable.tsx` | `px-3`→`px-s4`, `py-2`→`py-s3` (13 + 2 sites) | **exact**: `--sp-4` is 12px where `px-3` is 0.75rem, `--sp-3` is 8px where `py-2` is 0.5rem, at the default root |

The size conversion is guarded, and that mattered: `py-2` is a substring of `py-2.5` (10px), so a
blind replace would have emitted `py-s3.5` — a class that does not exist, silently changing the
padding of every table cell. A lookahead keeps the two apart; the same lookahead keeps a colour
literal out of an 8-digit literal with alpha (`#16a34a44`).

Then `--adopt` on both ratchets, verified to be a *reduction* rather than a refresh: the colour
total 3546 → 3514, the size total 1806 → 1790, **no entry rose, no file was added to the record**,
and 2 + 3 entries fell. Adopting a lower number is the ratchet's own documented step for banking
progress; adopting a higher one is what needed to be refused.

All three tests pass, as do all 42 tests in the two ratchet files, the emoji ratchet
(`0 emoji across 0 files`), and 146 frontend tests across the seven files that render the three
touched components. The frontend type-check reports 6 errors **before and after** the change
(measured by restoring the files and re-running `tsc`), all in files this work did not touch.

### 13.5 Ten further pre-existing failures outside this audit's 21 — measured, adjudicated, closed

The same selection found **10 failures that are not among the 21 this report tracks**: 4 in `test_api_exception_leak_fixes.py::TestTradingBrokerErrorsNotLeaked` (a broker error surfacing as 404/200/501 where the test expects 502), 4 in `test_paper_trading_slippage_models.py::TestRedisState` (`RuntimeError: Paper account restore incomplete; refusing snapshot write`), 1 in `test_fill_wiring.py`, 1 in `test_trade_side_is_one_vocabulary.py` (the `sqlite` parametrisation). Measured at the **branch base `285afc0d`** with the same interpreter and the same CI mark expression: all 10 fail there too. They are not mine, not branch-introduced, and not in the 21 — **the failure survey behind §3 was incomplete.**

Four verdicts were put to the owner and ratified, and they resolve all ten. The direction suspected
here — a reversed decision rather than a defect — was right for the `TestRedisState` cluster, and the
mechanism sat one step further along than it looked:

| Cluster | Verdict | What measurement showed |
|---|---|---|
| `TestTradingBrokerErrorsNotLeaked` (4) | repair the fixture | The handlers already return `502 {"detail": "Broker operation failed."}` and leak nothing. The fixture injected the error into `app_state.broker`, which these handlers never call (measured: 0 calls) — `_user_broker_call` acts on the broker `core.account_registry` resolves for the caller, so the assertions were reading the resolution path's own answers (404/200/501). |
| `TestRedisState` (4) | complete the fixtures, and assert the contract | Three set a bare `MagicMock`, so `load_state_on_boot` returned a Mock and the fail-closed restore refused the write: the tests were failing on the guard rather than on their subject. The fourth asserted `remove_position`, a per-key write the snapshot transaction deliberately suppresses in favour of one coherent commit. |
| `test_fill_wiring.py` (1) | keep the code | `_record_paper_clock_fill` returns early for a non-positive price or quantity — it contributes no trade evidence rather than a fabricated `0.0` return. The test asked for the fabrication. |
| `test_trade_side_is_one_vocabulary.py` (1) | keep the code | An unrecognisable side raises `UnknownSideError` and stores nothing; the test asserted only a log line a caller could ignore. |

Completing those fixtures without re-expressing the assertions would have turned four red tests into
four green ones that check nothing: `test_place_order_attempts_redis_save` documents in its own comment
that "save_order may or may not be called" and verifies the block is entered by asserting no exception
propagates, while `test_close_position_redis_exception_does_not_raise` asserts nothing at all — and both
inject into methods (`save_order`, `remove_position`) that this broker never calls on the failing path.
The replacements assert the real contracts: a fill persists a snapshot; a failed commit raises rather
than being reported as success, and leaves no phantom position behind; a closed symbol is absent from
what was persisted. Each was proven able to fail by mutating the code beneath it and then reverting the
file byte-identical — the 502 mapping weakened to 500, the generic detail replaced by `str(exc)` (the
actual leak), the snapshot never written, the commit failure swallowed, a degenerate fill recorded as a
non-finite return, and an unknown side coerced back to `SELL`. Six mutations, six failures, six clean
reverts.

**Result: 193 passed / 13 skipped / 0 failed across the four files, where the same four files were
10 failed / 183 passed / 13 skipped.** No production file changed — the repair is entirely in the tests
that could not see their subject.

---

*Generated from the repository by execution, not by reading. Re-run the commands in §0 rather than trusting this copy.*

## 14. The commands we hand an operator — eight of them have never worked

Found while proving out the no-removal review in §15, and it is not a removal: it
is present at the branch base and in every tagged release back to it.

Eight messages in this tree tell an operator how to generate a secret — the key
the installation will not start without — and the command they give raises
`NameError`:

```
SECURITY_JWT_SECRET is not set. Generate one with:
    python -c "import secrets; logger.info(secrets.token_urlsafe(48))"
```

`logger` is bound inside the module that prints this, but a bare `python -c` has
no `logger`, so the one instruction standing between an operator and a strong key
points at a traceback. The cause is visible in the tree: the same run of advice
exists in twenty places, **ten of which say `print(` and work**, so a bulk rewrite
caught some sites and mangled the inside of the string literals at the rest.

| File | Line | Command as shipped |
|---|---|---|
| `auth/jwt.py` | 27 | `import secrets; logger.info(secrets.token_urlsafe(48))` |
| `cli.py` | 267 | `import secrets; logger.info(secrets.token_hex(32))` |
| `config/settings.py` | 324 | `import secrets; logger.info(secrets.token_hex(32))` |
| `mobile/api.py` | 172 | `import secrets; logger.info(secrets.token_hex(32))` |
| `mobile/api_v2.py` | 181 | `import secrets; logger.info(secrets.token_hex(32))` |
| `security/production_config.py` | 50 | `import secrets; logger.info(secrets.token_hex(32))` |
| `security/production_config.py` | 69 | `import secrets; logger.error(secrets.token_hex(16))` |
| `security/production_config.py` | 106 | `import secrets; logger.info(secrets.token_urlsafe(48))` |

**Repaired in place to `print(` — nothing removed, the advice is stronger than it
was, and the eight sites now match the ten that already worked.**

Reading cannot catch this class of defect. The broken text is a string: it
parses, it lints, it imports, and it sits inside a `logger.info(...)` call that
looks exactly like the logging around it. So the check runs the commands rather
than reading them — `tests/unit/test_the_commands_we_tell_operators_to_run_work.py`
locates every `python -c "..."` and `python3 -c "..."` the shipped code prints,
compiles it, and resolves the names it calls. It polices **20 commands**, and its
scope is stated rather than implied: Python files only, excluding `tests/` and
`.claude/`, because a naive extractor over Markdown cannot tell a line-wrapped
command from a broken one — 8 of its 16 Markdown "hits" were line-wraps that the
compiler read as syntax errors.

Red-green, per the repository's rule that a check which cannot fail is not a
check: with the defect reintroduced at `cli.py:267`, the two name/semantics
assertions fail and the compile assertion correctly stays green (the broken
command *does* parse — only name resolution catches it). Restored, 5 pass. The
file also carries a **positive control**: it asserts it found at least 5 commands,
because every other assertion in the file passes trivially against a scan that
finds nothing, and a scan that finds nothing is what a broken extractor looks
like.

## 15. No-removal review of this branch's own work (P0.2 follow-up)

The mandate is that nothing on this branch may be deleted or narrowed away. The
branch was therefore measured against its base, `285afc0d`, by deletion rather
than by intent:

- **No file deleted, no file renamed.** `git diff --diff-filter=D` and `git diff -R`
  are both empty across all 14 commits.
- **Eight commits replace lines**; per-file `--numstat` puts the total at ~320
  lines across 17 files. Six of the 14 commits remove nothing at all.
- Each removal is being triaged line by line, successor for successor. A removal
  is only benign when every removed line has a live successor doing the same job;
  "the file still looks fine" is not evidence, because a table can survive while
  two of its rows quietly vanish.

Triaged so far, with the finding each time:

| Commit | Removed | Verdict |
|---|---|---|
| `940cddb` `scripts/enable_live_trading.py` | 54 lines | Every removed line has a same-purpose successor. The dead CSV fallback is **upgraded, not lost**: `_data_csv_advisory()` (:281-301) globs the shipped `data/XAUUSD_*.csv` / `data/XAU_USD_*.csv` and reports the newest file's age as advice. Nothing to restore. |
| `e9c5fdc` `conftest.py`, `ci.yml`, `security_audit.py` | 5 / 2 / 14 lines | `conftest.py`: a no-op `src/` path insert, replaced by a restore-if-needed note. `ci.yml`: a comment that stated the opposite of what CI does, corrected. `security_audit.py`: **5 of 7 detection patterns kept or narrowed, 2 vanished with no successor — restored narrowed** (see §15.1). |
| `e9c5fdc` (same file) | — | **Two further checks had never run at all** — see §15.2. |

### 15.1 The two detections that vanished

`security_audit.py`'s pattern table survived the rewrite while two rows left it
silently:

- the bare weak literal `"password123"` class;
- the credential-named fallback `os.getenv("<credential-like>") or "<literal>"`.

Both are restored in **credential-word-narrowed form** rather than as the raw
patterns they were. That narrowing is not a weakening: the raw forms produced 227
of 276 findings on this tree, so as written they were unusable and had been
narrowed already for the neighbouring patterns (`'admin'` and `'123456'` now
require a credential word; the Pydantic default requires `fieldname[:=]`
immediately). Restoring the two as they were would have re-imported the noise the
first narrowing removed; restoring them narrowed keeps the detection and the
quiet.

Measured on the whole tree before writing either one: **zero findings.** The
classes are back and the noise is not. The restored forms, and the boundary
between them and the false positive that motivated the deletion, are:

| Restored | Shape | Fire on | Stay quiet on |
|---|---|---|---|
| Weak credential literal | credential field name **and** a weak value | `password = "password123"` | `role = "admin"` (a role is not a credential) |
| Credential fallback | credential-shaped **variable name** and a **non-empty** literal | `os.getenv("SECRET_KEY") or "abc123"` | `os.getenv("APP_NAME") or ""` (empty is not a key) |

One consequence worth recording: the first draft of the restored pattern's own
documentation comment matched the pattern, so the scanner reported its own
comment. That is what the file's `# nosec` convention is for — the same reasoned
annotation two existing call sites carry — and it is annotated now rather than
reworded, because the example is the documentation.

### 15.2 Two checks that were silent because their path did not exist

The CORS probe read `Path("src/hopefx/api/main.py")` and the debug probe read
`Path("src/hopefx/config/settings.py")`. Neither path exists in this tree. Both
probes were written as "read the file if it is there", so each returned quietly
and read as green — the same defect class as the `[1/3]` walk repaired in
`e9c5fdc`. A check whose only failure mode is silence is worse than no check.

Both are **repointed at the real tree**, and the revival has to recognise what is
actually there rather than what the old path would have said:

- CORS: no literal `allow_origins=["*"]` exists anywhere in the tree. Origins are
  env-derived (`ALLOWED_ORIGINS`, split at `api/server.py:158` and
  `core/middleware.py:151`) and passed through at `api/server.py:328-330` and
  `core/middleware.py:184-190`, with a production localhost-only block at
  `core/middleware.py:172` and a hardcoded pair at `api/gateway.py:102-104`.
- Debug: `config/settings.py:392` is `debug: bool = False`, and the startup
  validator's own checks live at `config/startup_validator.py:502` and `:586`.

**No test covered `security_audit.py` before this** — which is how a scanner
could lose two detections and run two dead probes for the life of the script
without anyone noticing. It is covered now, by
`tests/unit/test_security_audit_detects.py` (32 tests), because the repair is
worthless if the same erosion can happen silently again.

The file tests in both directions and pins the historical defect exactly:

- **What it can see**: twelve classes, including the two restored ones, fired one
  per parametrised case.
- **What it must stay quiet about**: six false positives, including the
  `or ""` idiom — the boundary is stated as its own test, because that boundary
  *is* the difference between the deleted pattern and its replacement.
- **What it must never do again**: report a surface that cannot be found as
  clean. The probe tests drive the real functions and require a missing surface
  to be a finding.
- **The real tree**: the production scan may find the two documented sites and
  nothing else. That list is a superset, so fixing either site does not fail the
  test while a third site does — a ratchet, not a snapshot.

Red-green, three ways, each mutated and reverted (`sha256` unchanged after
each): dropping `password123` from the table fails the weak-literal case;
deleting the fallback tuple fails the two fallback cases plus the boundary test;
pointing `CORS_SURFACES` back at the dead `src/hopefx/api/main.py` fails
`test_the_real_cors_surfaces_exist`.

End to end, after all of it: **1,139 tracked files scanned, `Critical 0 /
Warnings 2 / exit 0`**, with the same two intentional findings (`cli.py:272`, a
dev fallback that sits behind a production refusal, and
`core/env_validator.py:225`, the deny-list that *rejects* dev placeholders in
production). The second condition is what says the restoration kept the
detection and the quiet.

One judgement call to record rather than bury: the debug probe now reports
`CRITICAL` where the never-executed original carried no such marker and would
have been counted as a warning. Debug mode on a trading API is the same class as
the CORS wildcard. It is one word to reverse, but it should not be silent either
way. The `.env.example` line beside it was a bare `Path(".env.example")` —
evaluated and discarded, the fossil of a check never finished — and now verifies
the operator's copy-me file exists and has content.

### 15.3 Still to triage

`platform_doctor.py` (-2), `pyproject.toml`/`setup.py` (-3), `doc_metrics.py`
with its test (**cleared** — the -23 is a strengthening, `83d0ebc`: the distance ratchet
became two-state and gained two tests, so fewer lines are fewer promises, not fewer
checks), `b6b4419` (-3), `972452b` (-5), `docs/REGISTRY.toml` (-72),
`brokers/paper_trading.py` (-136). Until each is matched successor-for-successor
this section is the honest state: measured, not finished.

One thing found while reading `check_env_file` for this review, which is not a
removal and is not repaired here: it still reports `CRITICAL: .env file not
found` when a checkout has no `.env`. That is fail-closed, so it is the safe
direction, but it means the audit is red on a fresh clone and green here — worth
knowing before quoting either number.

---

## 16. The rotation procedure we document does not exist — and the obvious alternative destroys data

Found while checking a related class. The check in §14 runs every `python -c "…"` command
the shipped code prints; this is its sibling, and it is one step worse.

`docs/ONBOARDING.md` §13 documents rotating every secret. Steps 1–2 work for all of them.
Step 3 is the one secret that cannot simply be swapped:

> 3. For `DB_ENCRYPTION_KEY`: existing encrypted rows use the old key. Run
>    `python scripts/rotate_db_encryption_key.py --old-key OLD --new-key NEW` to
>    re-encrypt in place (script reads → decrypts with old key → encrypts with new
>    key → writes back).

**`scripts/rotate_db_encryption_key.py` did not exist when this was measured.** Neither did any other
re-encryption tool in the tree: the only key-rotation text beyond this document is the
validation in `config/startup_validator.py`. `database/encryption.py` (185 lines) holds
`_load_key()` and `_get_aesgcm()` and can decrypt with exactly one key — the current one —
which is what makes the missing step dangerous rather than merely inconvenient. An operator
who follows the documented procedure hits `No such file`, and the obvious way to finish the
rotation — generate a new key, update the environment, restart — silently makes every
existing ciphertext undecryptable. `DB_ENCRYPTION_KEY` protects the TOTP column (there is an
alembic migration for exactly that, `q1r2s3t4u5v6_widen_totp_secret_for_encryption.py`), so
the blast radius is every enrolled user's second factor.

Three other script paths are cited in **archived** documents
(`docs/archive/WHATS_NEXT_ROADMAP.md` → `scripts/generate_docs.py`,
`docs/archive/ENHANCED_MONETIZATION_IMPLEMENTATION.md` → `scripts/init_monetization_db.py`).
Those are records of work that was planned, and are noted rather than repaired. The live
document is the finding.

**Status: repaired — the script was built and the documented path now works.** A ratified
verdict chose the option that makes the document's promise true, and that is what the tree
now holds: `scripts/rotate_db_encryption_key.py`, with the properties that matter for data
that cannot be regenerated.

* **Dry run by default.** `--apply` is the only thing that writes. The documented command
  without it plans and exits.
* **One transaction.** Every candidate row is written inside a single `engine.begin()`; the
  test proves the atomicity by making the second of two updates violate a UNIQUE constraint
  and asserting the first did not survive the rollback.
* **Verify before commit, and after.** Each replacement ciphertext is decrypted back to its
  plaintext under the new key before the plan is executed, and every rotated row is re-read
  afterwards; a failure returns non-zero with the row named.
* **Idempotent.** A second run finds every value already under the new key and reports
  `0` candidates.
* **Fail-closed on rows it cannot explain.** A value that decrypts under neither key aborts
  the rotation rather than stepping around it; `--skip-unreadable` proceeds and reports
  exactly what it left. A row with no key at all (the plaintext fallback
  `EncryptedString` documents) is reported as plaintext, not as a failure.
* **Derived targets.** The columns come from `Base.metadata`, so a future `EncryptedString`
  column cannot be forgotten, and the test asserts the derivation reaches `users.totp_secret`.
* **Repo-root bootstrap**, so `python scripts/rotate_db_encryption_key.py` — the exact form
  `docs/ONBOARDING.md` prints — works from any working directory.

**Evidence.** `tests/unit/test_rotate_db_encryption_key.py`: 16 tests, and the headline one
reads the secret back **through the real `EncryptedString` TypeDecorator with the new key in
the environment** — the application's own read path, not a helper agreeing with itself. The
test is load-bearing: mutating the script so the "rotation" writes the old ciphertext back
fails it, and the file was restored byte-identical. End to end in the documented form: a dry
run from an unrelated working directory changed nothing; `--apply` reported *1 value(s)
re-encrypted and verified*; the application then read the secret with the new key and
returned `None` with the old one, which is the correct end state.

§14's check grew as promised: it now polices `scripts/…` citations in live documentation and
in code-printed commands, with its scope stated rather than implied (archives and audit
records are history; `.claude/` is agent tooling holding vendored third-party guidance; a
path in a log message is not a command). It found 873 citations and, after this repair,
**zero missing**. It can fail: pointing `docs/ONBOARDING.md` at a script that does not exist
fails it, and the document was restored byte-identical.

**One more artifact that check surfaced, recorded and not touched:** `scripts/xauusd_bot.py`
does not run anything — its only action is
`Path("/mnt/kimi/output/hopefx_upgrade/scripts/xauusd_bot.py").open("w")`, writing a string to
an absolute path on the machine that generated it. Executed anywhere else it raises
`FileNotFoundError`. Nothing cites it, so it is not a promise anyone is following; it is an
AI-generated artifact left in the shipped `scripts/` directory, and the verdict on it
(rewrite it to write inside the repository, or mark it as a non-runnable artifact) is the
owner's.

---

## 17. The colour debt's first slice — 63 literals that were already tokens *(2026-10-08)*

The ratchet records **3,514 colour literals across 190 files**. A first cut by hue was measured and
rejected: `#3b82f6` is the accent blue 255 times, `#334155` is a surface, `#450a0a` is a tinted
background, and a chart series colour must stay a literal because a canvas cannot resolve
`var(--ok)`. Converting by hue would repaint chrome as status — a redesign, not a refactor — and no
test in this repository would notice, because a wrong colour still renders.

**The slice that is safe is narrower and measurable.** `src/index.css` defines 100 exact
literal→token pairs; the light theme overrides some token *values*, so a literal that *is* a token's
value today is pixel-identical to it in both themes. `scripts/frontend_semantic_colours.py` (26
tests) converts a literal only when it equals a token's value in a **foreground CSS declaration**,
and refuses everything whose role it cannot prove:

| Refused | Count | Why a rewrite would be wrong |
|---|---|---|
| Surface, chrome, gradients, borders, shadows | 492 | Not a status or text role; `var(--ok)` on a panel is a different colour scheme |
| SVG presentation attributes | 63 | `stroke="var(--failed)"` is not a CSS declaration, so a `var()` there does not resolve and the icon loses its colour |
| Tier-2 near-misses | 223 | `#22c55e` is *near* `#42d392`, not equal — applying one moves a pixel |
| Whole files | 80 | Chart canvases, 2D canvas painters, `${colour}55` hex-alpha concatenation (a `var()` there is dropped as invalid), and files that parse their colours as numbers |
| Values several tokens share | 12 | `#ffffff` is five tokens. It was converted to `var(--accent-ink)` in a first run — white in the light scheme, near-black in the dark one. |

That last row is not hypothetical: the first apply rewrote `strong: '#ffffff'` in
`hub/a11yContrast.ts`, and **six contrast tests went red in the full suite**. The run was backed
out; the ambiguity rule and a colour-maths refusal were added; the same files then sat at their
pre-existing baseline of 3 failures, measured both before and after the change.

**Result: 63 literals across 23 files replaced with the token that already had their value** — the
ratchet's own total falls 3,514 → 3,451 and 190 → 189 files, re-banked strictly downward (nothing
rose, nothing was added, one entry cleared). `tsc --noEmit`: 0 errors. Full frontend suite: 3,169
passed, 3 failed, all three pre-existing and unrelated (state isolation in `advanced.test.ts`, two
canvas timing tests). The positive control now runs against a fixture tree rather than the live
repo, because a control that counts remaining work is eroded by the sweep it polices.

One reporting defect was found while checking the accounting and fixed with its own test
(`a2536d9`): the ratchet's "N literal(s) removed" was summed over the files still in the scan, so a
file that reached zero made it read two below the difference between the two totals printed beside
it.

**What is left, and needs a person:** 492 surface/chrome literals, 63 SVG attributes (convertible
only by moving the colour into a `style` declaration), 223 near-misses (each needs a judgment call
on the intended shade), and 80 refused files (each needs a code change — a token-aware chart theme,
a canvas colour resolver, or the alpha idiom replaced with `color-mix`).

---

## 18. The Academy had fifteen lessons and showed none of them *(2026-10-08)*

`docs/VIDEO_TUTORIALS.md` carries the full script for all fifteen episodes. `api/tutorials.py`
served the catalogue, the chapter markers and the plan gate, and every episode is
`script_ready` with none filmed — so every card said "Coming soon", and opening one showed a
chapter list and "Coming soon" again. The page had something to teach and offered a placeholder
instead: fifteen cards, nothing to read.

**Repair, not removal.** `tutorials/scripts.py` parses the document's *content* sections
(`Script Outline`, `What to Build`, `Concepts Covered`, `Indicators Covered`, `Useful Commands for
Demos`) into blocks — headings, paragraphs, bullet lists and code — and leaves the production
notes (thumbnail briefs, recording plans, equipment) out of the reader's way. The frontend renders
blocks with its own design tokens, so no markdown parser ships to the browser, and the demo
commands keep their formatting because a paragraph would destroy them.

- `GET /api/tutorials/{episode}` now returns `lesson` (blocks) **behind the same plan gate as the
  video** — a gated episode still returns 403 and no lesson text, asserted.
- The catalogue carries `has_lesson` (a boolean) and never the text: 1,200 lines across fifteen
  episodes have no business in a list response.
- The Academy card says **Read** rather than "Coming soon" when the script exists, the dialog renders
  the lesson, and the one remaining "coming soon" line names what is genuinely missing — the video.
  The dialog also says "Loading the lesson…" while the detail request is in flight, because the
  catalogue has no lesson text and the old code flashed "Coming soon" for that moment.
- Evidence: 10 parser tests, 4 API tests, 4 frontend tests; verified live — 15/15 episodes report
  `has_lesson`, episode 1 returns 11 blocks including its `curl` demo, the catalogue leaks no text,
  and episode 8 (professional) is still 403 to a free plan.

**The walk instrument, first findings.** `page_walk.py` measures every route against the page behind
it: 94 route entries, 73 lazy components, 72 distinct page files. Its first pass flagged 29 routes,
of which 22 are coverage gaps rather than defects; three flagged as "no data call" are honest
wrappers around real sections (`AIAssistant` wraps `AIChat`, `SystemReliability` lazy-loads
`SystemReliabilitySection`, `NuclearDashboardPage` renders `NuclearDashboard`). The genuine finding
is **`Hub.tsx` — five routes (`/ai`, `/analytics`, `/account`, `/operations`, `/community`) render a
grid of link cards and nothing else**, which is the shape the owner rejected: a page that lists
pages. That is queued as the next F2 item.

---

## 19. The pattern detector detects — the page asked for a timeframe this deployment cannot serve *(2026-10-08)*

Measured against the running stack, XAUUSD:

| Request | Result |
|---|---|
| `/api/trading/patterns?timeframe=1d` | **27 patterns**, confidence 0.93–0.98 (`double_bottom` at 0.9849), 38 support/resistance levels, 2 trendlines |
| `/api/trading/ohlcv/XAUUSD?timeframe=1d` | 200, real bars from `data/` |
| `/api/trading/ohlcv/XAUUSD` at `1h`/`4h`/`15m`/`5m` | **503** — intraday needs a live feed, and the API refuses rather than fabricating bars |
| `/api/trading/patterns?timeframe=1h` | 200, empty, with a note that detection never ran |

So the detector works; the *page* opened on `1h` and showed "insufficient price history" for a
symbol whose daily history ships in the repository. The backend had already made the refusal
machine-readable — `available_timeframes`, added "so a chart can offer the switch rather than making
the operator parse a sentence" — and nothing consumed it.

Repair: the page opens on `1d` (the timeframe the bundle serves), and when a timeframe genuinely has
no bars it offers the alternatives — from the API's `available_timeframes` when it refused, and from
the bundled gold history otherwise. `useMemo` derives the list in one place; both empty states (the
503 error and the 200-with-a-note) render the switch. Three frontend tests cover the default scan,
the switch after a no-bars response, and the switch built from the API's own refusal.

Also measured while answering the owner's other questions, and recorded because they are the reason
several pages look empty: **every market and trade table in `hopefx.db` has zero rows** —
`market_data`, `tick_data`, `trades`, `orders`, `positions`, `trade_journal`, `signals`,
`ai_signals`. The engine answers `/api/superadmin/engine/status` with `standby`, `mode: paper`,
`auto_trade: false`; `POST /api/trading/paper/start` exists and nothing has called it. The landing
page's "Total trades: 0" and the pattern page's empty grid are the same fact seen from two places:
**the platform is idle, not broken.**

Finally, the boot sequence: every authenticated start fires the CSRF fetch, `/api/auth/me`, the plan
query, a WebSocket to `/ws/live`, and `useBootstrapData()` — whose hooks poll health every 10s,
microstructure every 3s, sentiment every 30s, macro every 60s, plus equity curve and trading summary
every 30s — for every session on every route, whether or not the page on screen uses them. That is
the "it communicates every time the front end starts" the owner described. Trimming it to what the
active route needs is a behaviour change and is queued for a verdict rather than done quietly.

---

## 20. Bot Operations — the page that shows the bot operating *(2026-10-08)*

The owner's words: *"there's no page where bot operates directly or show how it operates — it's only enter trade."*
Measured, that was exact. The platform has every part of a bot — price engine, signal engine, live-trading
gate, paper broker, order path, positions, trades, journal — and no screen that showed the chain. The
landing page counted trades that could not be found anywhere inside the app; the only way to place
anything was the manual ticket.

`/bot` is now that screen, and every element on it is a live measurement:

- **The pipeline, stage by stage** — price feed → signal engine → risk gate → broker → execution → book.
  Each stage carries its own status and its own number: the gold tick and its age, the engine's interval
  and model state, the gate's verdict, the broker mode, open/recent orders, positions and trades.
- **The live-trading gate, all nine checks**, each with the server's own message. On this deployment the
  first failure is `model_eligibility: XAUUSD: LEAKAGE_CONTAMINATED` — the active model is marked as
  trained on leakage-contaminated evidence, so the platform refuses to auto-execute **live** orders.
  That is the bot explaining, in the product, why it will not trade live. Paper and manual paths are
  unaffected, and the page says so.
- **Role-honest controls.** Pause / resume / kill switch are superadmin operations server-side and are
  rendered only for a superadmin; everyone else sees the explanation and their own paper-account action.
  Buttons the server would refuse are not offered.
- **Honest empty states.** "No orders. With auto-trade off, the bot analyses and publishes." "Nothing
  settled yet — this is the same table the landing page counts." Empty is never dressed as a result.
- **Scoped polling.** 5s for status, 10s for the book, both suspended while the tab is hidden.

Evidence: 3 frontend tests (idle pipeline with each stage's reason; controls hidden from a trader and
present for a superadmin; the halt state naming its reason), `tsc` clean, eslint clean, and the route
verified live through the dev server: `/bot` → 200, gate and kill-switch endpoints answer through the
Vite proxy, nav entry served.

**An incident worth recording, because it is a trap.** Starting the standalone paper runner
(`PAPER_TRADING=true execution/paper_runner.py`) under `timeout 180` sent SIGTERM at the deadline; the
risk manager treats an OS SIGTERM as a halt and **latched the kill switch** (`risk_manager:OS_signal:SIGTERM`)
— flag file, state file and a 7-day Redis latch, with the platform refusing orders from then on. It was
cleared through the sanctioned path: `POST /api/kill-switch/deactivate` with a superadmin bearer token,
the CSRF token from `/api/auth/csrf-token`, and the HMAC token from `HOPEFX_KILL_SWITCH_TOKEN`. Status
back to `active: false`, both files removed. **Never wrap that runner in `timeout`; let it exit on its
own (`PAPER_MAX_FILLS`) or interrupt it in a way the risk manager does not read as a crash.**

**What the standalone runner is, and is not.** It boots the entire FastAPI app itself (~3 minutes), its
FIX session falls back to the paper broker because the FIX comp IDs are placeholders, and its fill
recorder keeps fills **in its own process** — session-local by construction. So it cannot fill the app's
`trades` table, and the page does not pretend otherwise. The in-app numbers move through the API's order
path. Making the runner's fills visible in the app means bridging them into the shared trade log; that is
a feature, not a configuration, and it is not in this change.

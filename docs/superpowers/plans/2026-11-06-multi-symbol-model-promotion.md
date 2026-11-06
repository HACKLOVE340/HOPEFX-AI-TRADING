# Multi-Symbol Model Promotion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Train and evaluate isolated candidates for the approved multi-instrument universe, and atomically activate a per-symbol model bundle only when every existing promotion gate passes.

**Architecture:** Keep per-symbol training artifacts isolated and provenance-bound. Extend the model registry with a symbol-to-active-model map and a bundle operation that validates every candidate before mutation; preserve the existing single-model API and legacy XAUUSD pointer for compatibility. Inference resolves the requested symbol through that map and refuses unknown or invalid entries. The Actions workflow refreshes/validates approved data, trains the complete bundle, and promotes only with genuine artifact-bound trade evidence and P&L reconciliation; unavailable evidence blocks the whole bundle.

**Tech Stack:** Python 3.12, pandas, pytest, YAML-parsed GitHub Actions workflows, existing `ModelRegistry`, existing approved market export pipeline.

**Spec:** `docs/superpowers/specs/2026-11-06-multi-symbol-model-promotion-design.md`

## Global Constraints

- The initial bundle contains the eight symbols with daily exports recorded in `data/approved_sources/manifest.json`; it does not claim that every member of `ml/symbol_universe.py` has approved input data.
- Every candidate must pass all existing freshness, serving provenance, statistical quality, base-rate skill, Sharpe, artifact-integrity, P&L reconciliation, and artifact-bound realized trade-evidence checks.
- Any bundle failure leaves all previously active model mappings and the legacy serving pointer unchanged.
- Missing, stale, synthetic, or unverifiable data/evidence is a refusal, never a successful zero or a bypass.
- Do not change `SIGNAL_ENGINE_SYMBOLS`, live-trading opt-ins, broker configuration, risk gates, or kill switches.
- No workflow may fabricate trade evidence, make live broker calls without an explicitly configured real evidence source, or report promotion success if registry activation did not complete.
- No new package dependency is introduced.

---

## File map

| File | Responsibility |
|---|---|
| `scripts/ci/model_bundle.py` (new) | Load and verify the exact configured set of approved daily sources, produce deterministic per-symbol candidate descriptors, and validate bundle completeness. |
| `scripts/retrain_horizon5.py` | Continue to train one isolated symbol candidate; accept the approved symbol data schema and record source identity in candidate metadata without writing serving files. |
| `scripts/ci/gate_candidate_model.py` | Retain single-candidate quality checks and expose a bundle gate that refuses incomplete or mismatched candidate/evidence sets. |
| `ml/model_registry.py` | Add symbol-specific active lookup and all-or-nothing promotion while preserving existing `active_version()` and `promote()` behavior for existing callers. |
| `ml/model_eligibility.py` | Resolve and verify the model mapped to the requested instrument rather than applying a single global model to every symbol. |
| `ml/live_inference.py`, `ml/inference_engine.py`, `ml/advanced_predictor.py`, `core/live_trading_gate.py` | Update only call sites that currently assume one global active model; keep existing refusal semantics. |
| `.github/workflows/retrain.yml`, `.github/workflows/quarterly_retrain.yml` | Refresh approved multi-symbol daily data, train isolated candidates, run bundle gates, and report blocked versus completed promotion accurately. |
| `tests/unit/test_model_bundle.py` (new) | Test approved source validation, configured symbol completeness, candidate identity, and failure behavior. |
| `tests/unit/test_model_registry_symbol_bundle.py` (new) | Test symbol lookup, every promotion refusal, all-or-nothing activation, and legacy registry behavior. |
| `tests/unit/test_model_eligibility_symbol_routing.py` (new) | Test symbol-specific inference eligibility and refusal for missing, stale, mismatched, or tampered candidates. |
| `tests/unit/test_retrain_workflow_checks_its_own_output.py` | Assert both workflows train the approved bundle, gate the complete output, and do not claim success or skip real evidence requirements. |
| `tests/unit/test_retrain_horizon5_data_source_and_output.py` | Assert candidate training reads only the selected approved source and preserves isolated output semantics. |
| `docs/ai/MASTER_OUTSTANDING.md`, `AGENTS.md`, `CLAUDE.md` | Update only measured A0 status and contributor routing/state made stale by this implementation; keep unclosed evidence blockers explicit. |

## Task 1: Verified Multi-Symbol Candidate Inputs

**Files:**
- Create: `scripts/ci/model_bundle.py`
- Modify: `scripts/retrain_horizon5.py`
- Test: `tests/unit/test_model_bundle.py`
- Test: `tests/unit/test_retrain_horizon5_data_source_and_output.py`

**Interfaces:**
- Produce `approved_daily_sources(manifest_path: Path) -> dict[str, ApprovedSource]`, where each `ApprovedSource` contains canonical symbol, resolved path, source name, SHA-256, first/last timestamps, and validation status.
- Produce `validate_candidate_bundle(candidate_root: Path, expected_symbols: Sequence[str]) -> tuple[bool, str]`; the set of candidate symbols must exactly equal the expected symbol set.
- `scripts/retrain_horizon5.py` consumes one approved CSV/GZIP CSV and writes only into its provided candidate directory. It records canonical symbol and source SHA-256 in `advanced_oos_meta.json`.

- [ ] **Step 1: Write a failing approved-manifest validation test**

```python
def test_approved_daily_sources_verify_hashes_and_reject_unlisted_inputs(tmp_path):
    source = tmp_path / "EURUSD_D1.csv.gz"
    source.write_bytes(b"fixture")
    manifest = write_manifest(tmp_path, source, symbol="EURUSD", timeframe="D1")

    approved = approved_daily_sources(manifest)

    assert set(approved) == {"EURUSD"}
    assert approved["EURUSD"].sha256 == sha256_file(source)
    source.write_bytes(b"changed")
    assert approved_daily_sources(manifest) == {}
```

- [ ] **Step 2: Run the focused test and confirm it fails because the module/API is absent**

Run: `pytest tests/unit/test_model_bundle.py::test_approved_daily_sources_verify_hashes_and_reject_unlisted_inputs -q`

Expected: FAIL because `scripts.ci.model_bundle.approved_daily_sources` is not implemented.

- [ ] **Step 3: Implement manifest-driven data loading**

Read only `source_kind == "source"` daily entries from the supplied manifest. Require each path to resolve beneath the configured approved-data root, verify SHA-256 against the manifest, require `validation.valid is True`, parse and check chronological timestamps, and reject duplicate symbols, malformed entries, missing files, digest mismatches, or an unexpected source/timeframe. Never infer approval from a filename.

- [ ] **Step 4: Add failing candidate-set completeness tests**

```python
def test_candidate_bundle_refuses_missing_or_extra_symbols(tmp_path):
    create_candidate(tmp_path, "XAUUSD")
    create_candidate(tmp_path, "EURUSD")

    ok, reason = validate_candidate_bundle(tmp_path, ["XAUUSD", "EURUSD", "GBPUSD"])

    assert not ok
    assert "GBPUSD" in reason
```

- [ ] **Step 5: Run the focused tests and implement exact-set candidate validation**

Run: `pytest tests/unit/test_model_bundle.py -q`

Expected: first the missing/extra-symbol test fails; after implementation all tests pass. Candidate metadata must name the same canonical symbol and source digest as the approved descriptor. Reject candidates with absent or mismatched provenance.

- [ ] **Step 6: Add failing tests for the retrainer's approved CSV schema and isolated output**

```python
def test_retrainer_accepts_timestamp_utc_gzip_input_and_records_source_hash(tmp_path):
    source = write_approved_daily_gzip(tmp_path / "EURUSD_D1.csv.gz")
    output = tmp_path / "candidate"

    result = run_retrain(source, symbol="EURUSD", output_dir=output, source_sha256=sha256_file(source))

    assert result.meta["symbol"] == "EURUSD"
    assert result.meta["source_sha256"] == sha256_file(source)
    assert not (SAVED_MODELS / "registry.json").exists()
```

- [ ] **Step 7: Implement the narrow input/provenance extension and run tests**

Support `timestamp_utc` and gzip input using existing pandas functionality. Record the digest passed by the workflow and verify it against the actual source before training. Preserve the existing single-source behavior and output-dir isolation.

Run: `pytest tests/unit/test_model_bundle.py tests/unit/test_retrain_horizon5_data_source_and_output.py -q`

Expected: PASS.

## Task 2: Symbol-Aware Registry and Atomic Bundle Promotion

**Files:**
- Modify: `ml/model_registry.py`
- Create: `tests/unit/test_model_registry_symbol_bundle.py`
- Reuse: `tests/unit/model_trade_fixture.py` only for isolated unit-test fixtures; production evidence must be generated from real realized trades.

**Interfaces:**
- Add `active_version_for_symbol(symbol: str) -> dict[str, Any] | None`.
- Add `promote_bundle(candidate_names: Sequence[str], *, expected_symbols: Sequence[str]) -> dict[str, Any]`.
- Registry schema adds `active_models: dict[str, str]`; the existing `active_version` remains the XAUUSD compatibility entry when XAUUSD is in the bundle.
- Existing `promote(name)` and `active_version()` retain their public behavior.

- [ ] **Step 1: Write failing tests for symbol lookup and unknown symbol refusal**

```python
def test_active_version_for_symbol_returns_only_that_symbols_active_entry(registry_with_active_bundle):
    assert registry_with_active_bundle.active_version_for_symbol("EURUSD")["name"] == "eur_candidate"
    assert registry_with_active_bundle.active_version_for_symbol("XAUUSD")["name"] == "xau_candidate"
    assert registry_with_active_bundle.active_version_for_symbol("GBPUSD") is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_model_registry_symbol_bundle.py::test_active_version_for_symbol_returns_only_that_symbols_active_entry -q`

Expected: FAIL because the symbol-specific registry API does not exist.

- [ ] **Step 3: Implement read-only symbol lookup and legacy migration view**

Read `active_models` when present. For a legacy manifest without it, expose the existing active entry only for its declared symbol(s); do not infer missing symbol coverage. Require explicit active state and symbol agreement.

- [ ] **Step 4: Write failing atomicity tests for candidate and activation failures**

```python
def test_one_failed_candidate_leaves_entire_active_bundle_unchanged(registry_with_active_bundle):
    before = registry_with_active_bundle._load()
    with pytest.raises(RuntimeError, match="BLOCKED"):
        registry_with_active_bundle.promote_bundle(
            ["fresh_skilled_candidate", "candidate_missing_trade_evidence"],
            expected_symbols=["EURUSD", "XAUUSD"],
        )
    assert registry_with_active_bundle._load() == before


def test_bundle_refuses_incomplete_symbol_set_without_mutation(registry_with_active_bundle):
    before = registry_with_active_bundle._load()
    with pytest.raises(RuntimeError, match="symbol set"):
        registry_with_active_bundle.promote_bundle(["eur_candidate"], expected_symbols=["EURUSD", "XAUUSD"])
    assert registry_with_active_bundle._load() == before
```

- [ ] **Step 5: Run tests to confirm they fail for the expected missing behavior**

Run: `pytest tests/unit/test_model_registry_symbol_bundle.py -q`

Expected: FAIL because `promote_bundle` is absent.

- [ ] **Step 6: Implement preflight-all-then-single-manifest-commit bundle promotion**

Refactor the existing promotion gate evaluation into a side-effect-free per-entry preflight shared by `promote()` and `promote_bundle()`. Preflight every candidate's recency, symbol/timeframe/horizon, statistical and skill checks, P&L reconciliation, artifact digest, and candidate-bound trade evidence before changing any states. Require exact symbol-set equality and one candidate per canonical symbol. Only after every preflight passes, update all entry states plus `active_models` and legacy `active_version` in a single atomic manifest save. Make a serving-pointer update failure observable and restore the old manifest/pointer before returning failure. Do not mark candidates promoted when activation failed.

- [ ] **Step 7: Prove each fail-closed gate preserves registry state**

Add parametrized tests injecting rejection at each preflight (stale, bad provenance, failed Sharpe, base-rate refusal, unavailable P&L reconciliation, changed digest, missing/mismatched trade ledger) and at manifest/pointer activation. Assert byte-equivalent registry state and old serving targets after every failure.

Run: `pytest tests/unit/test_model_registry_symbol_bundle.py tests/unit/test_model_registry_gates.py tests/unit/test_registry_rollback_restores_pointer.py -q`

Expected: PASS, including unchanged historical single-model promotion tests.

## Task 3: Route Inference by Requested Symbol

**Files:**
- Modify: `ml/model_eligibility.py`
- Modify: `ml/live_inference.py`
- Modify: `ml/inference_engine.py`
- Modify: `ml/advanced_predictor.py`
- Modify: `core/live_trading_gate.py`
- Create: `tests/unit/test_model_eligibility_symbol_routing.py`
- Review callers: `ml/__init__.py`

**Interfaces:**
- `active_model_eligibility(symbol, ...)` retrieves `registry.active_version_for_symbol(symbol)` when the registry supports symbol maps and applies the same digest, leakage, timeframe, horizon, and recency checks to that exact entry.
- Existing single-model manifests remain supported only for symbols explicitly listed in the active entry.

- [ ] **Step 1: Write failing eligibility tests for per-symbol model identity**

```python
def test_eligibility_uses_model_mapped_to_requested_symbol(registry_with_active_bundle):
    result = active_model_eligibility("EURUSD")
    assert result.allowed
    assert result.model == "eur_candidate"


def test_eligibility_refuses_symbol_absent_from_active_bundle(registry_with_active_bundle):
    result = active_model_eligibility("GBPUSD")
    assert not result.allowed
    assert result.code == "NO_ACTIVE_MODEL"
```

- [ ] **Step 2: Run the tests and confirm they fail against global active lookup**

Run: `pytest tests/unit/test_model_eligibility_symbol_routing.py -q`

Expected: FAIL because eligibility uses only `registry.active_version()`.

- [ ] **Step 3: Implement symbol-scoped eligibility**

Use the exact requested symbol's registry entry and call integrity verification for that version. Do not fall back to another symbol's candidate or the legacy XAUUSD pointer when lookup is missing.

- [ ] **Step 4: Update inference consumers to load the eligible entry's artifact**

At each mapped call site, pass the requested symbol through to registry lookup and ensure the loaded model path/name matches the eligible entry. Preserve explicit refusal on mismatch; do not silently load a global current model for a different symbol.

- [ ] **Step 5: Run relevant inference and live-gate tests**

Run: `pytest tests/unit/test_model_eligibility_symbol_routing.py tests/unit/test_model_promotion_serving_provenance.py tests/unit/test_live_trading_gate.py tests/unit/test_core_live_trading_gate.py tests/unit/test_ml_feature_frame_columns.py -q`

Expected: PASS. Existing XAUUSD behavior remains compatible; non-XAU symbols without mapped candidates remain blocked.

## Task 4: Full Bundle Retraining and Conditional Workflow Activation

**Files:**
- Modify: `.github/workflows/retrain.yml`
- Modify: `.github/workflows/quarterly_retrain.yml`
- Modify: `scripts/ci/gate_candidate_model.py`
- Use: `scripts/fetch_approved_market_exports.py`
- Modify: `tests/unit/test_retrain_workflow_checks_its_own_output.py`
- Test: `tests/unit/test_candidate_model_gate.py`

**Interfaces:**
- `python scripts/ci/gate_candidate_model.py --bundle-dir DIR --expected-symbols SYMBOL,...` validates exact bundle completeness and each candidate's existing readiness checks.
- `python scripts/ci/promote_model_bundle.py --bundle-dir DIR --expected-symbols SYMBOL,...` invokes the registry's bundle preflight/activation and exits nonzero with a precise refusal if real trade or reconciliation evidence is unavailable.

- [ ] **Step 1: Write workflow contract tests for the complete approved symbol set**

```python
@pytest.mark.parametrize("workflow_file", ["retrain.yml", "quarterly_retrain.yml"])
def test_full_retrain_workflow_fetches_and_trains_complete_approved_daily_bundle(workflow_file):
    workflow = load_workflow(workflow_file)
    full_job = workflow["jobs"]["full-retrain"]
    runs = "\n".join(step.get("run", "") for step in full_job["steps"])
    assert "fetch_approved_market_exports.py" in runs
    assert "--bundle-dir" in runs
    assert "promote_model_bundle.py" in runs
    assert "write-all" in full_job.get("permissions", {}).values()
```

- [ ] **Step 2: Run tests to verify current workflows fail the desired contract**

Run: `pytest tests/unit/test_retrain_workflow_checks_its_own_output.py -q`

Expected: FAIL because current workflows train only one symbol and do not invoke bundle promotion.

- [ ] **Step 3: Implement bundle candidate gating**

Read the approved manifest, require the exact eight-symbol set named in the design spec, run the existing single-candidate skill/Sharpe/freshness checks for each candidate, and verify exact artifact/source identities. Any missing symbol or failed per-candidate gate refuses the bundle.

- [ ] **Step 4: Add registry promotion command with fail-closed real-evidence behavior**

Load the bundle candidate manifest and registry, require candidate-bound realized trade ledgers and a fresh successful P&L reconciliation snapshot for every candidate, then call `ModelRegistry.promote_bundle`. The command must never manufacture evidence or call a real broker. Without evidence, return nonzero and leave registry bytes unchanged.

- [ ] **Step 5: Configure both Actions workflows**

Keep the existing isolated candidate directory. Refresh approved histories using the existing export utility with the exact eight daily symbols, verify the generated manifest, then train one candidate per symbol with the same six-year training / two-year OOS window. Upload diagnostics regardless of promotion readiness. Run bundle readiness and promotion only after all candidates are verified. Preserve read-only repository permissions unless the implementation proves a repository write is required and safe; do not add GitHub credentials or push commits from the workflow. A failed real-evidence gate must surface as promotion refused, not promotion complete.

- [ ] **Step 6: Update workflow assertions and run focused suite**

Run: `pytest tests/unit/test_retrain_workflow_checks_its_own_output.py tests/unit/test_candidate_model_gate.py tests/unit/test_model_bundle.py -q`

Expected: PASS for both workflows; workflows remain unable to claim active promotion without valid external evidence.

## Task 5: Documentation, Safety Proof, and Delivery

**Files:**
- Modify: `docs/ai/MASTER_OUTSTANDING.md`
- Modify: `AGENTS.md`
- Modify: `CLAUDE.md`
- Verify: `docs/ai/OWNER_DIRECTIVES.md`, `docs/GATE_EVIDENCE.toml`, `tests/unit/test_gate_evidence.py`
- Verify: `scripts/doc_metrics.py`, `scripts/verify_skill_claims.py`

- [ ] **Step 1: Write documentation assertions for true current status**

Add a test that asserts the A0 documentation distinguishes implemented multi-symbol training from whether each candidate is promotion-qualified, and that live trading remains unchanged.

- [ ] **Step 2: Update current documentation from measured outputs**

Update the A0 summary, routing tables, test commands, and outstanding blockers. Do not mark A0 fully closed unless all eight symbols have passing real evidence and active registry mappings. Do not alter owner directives or historical evidence to make the new workflow appear successful.

- [ ] **Step 3: Run targeted validation**

Run:

```bash
pytest tests/unit/test_model_bundle.py tests/unit/test_model_registry_symbol_bundle.py \
  tests/unit/test_model_eligibility_symbol_routing.py \
  tests/unit/test_retrain_workflow_checks_its_own_output.py \
  tests/unit/test_candidate_model_gate.py -q
ruff check scripts/ci/model_bundle.py scripts/ci/gate_candidate_model.py scripts/ci/promote_model_bundle.py \
  scripts/retrain_horizon5.py ml/model_registry.py ml/model_eligibility.py ml/live_inference.py \
  ml/inference_engine.py ml/advanced_predictor.py core/live_trading_gate.py
python scripts/doc_metrics.py --check
python scripts/verify_skill_claims.py
python -m ml.verify_model --ci-quarantine
```

Expected: tests and checks pass; any missing real promotion evidence is reported as an explicit refusal rather than counted as passing.

- [ ] **Step 4: Prove failure leaves old registry and serving state unchanged**

Run the injected gate and activation failure tests from Task 2, then inspect the registry JSON and current pointer hashes before and after the refused promotion. Confirm that no active entry, mapping, or pointer changed.

- [ ] **Step 5: Run secret and CodeQL checks, then commit/push**

Run secret scanning for all changed paths; resolve any findings before commit. Commit in focused slices using the repository's imperative commit convention and push only through the session progress tool. Request independent review of the final diff. Do not claim deployed runtime proof; no production deployment is authorized by this design.

## Plan self-review

- **Spec coverage:** approved dataset provenance and multi-year freshness (Task 1 and Task 4); per-symbol training and metrics (Tasks 1 and 4); registry mapping and inference (Tasks 2 and 3); artifact integrity, real trade evidence and reconciliation (Tasks 2 and 4); all-or-nothing refusal (Task 2); unchanged live trading and documentation (Task 5).
- **Placeholders:** none; every code or validation task names files, interfaces, assertions, commands, and expected results.
- **Type consistency:** registry methods return registry entries or bundle reports; eligibility continues to return `ModelEligibility`; source validation returns `ApprovedSource` records; all task consumers use those names consistently.
- **Operational boundary:** this implementation automates candidate evaluation and registry activation only when genuine evidence already exists. The hosted Actions runner must not invent or fabricate broker/reconciliation evidence; otherwise the bundle remains blocked.

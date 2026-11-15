# Multi-Symbol Model Promotion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Train and evaluate isolated candidates for the approved multi-instrument universe, and atomically activate a per-symbol model bundle only when every existing promotion gate passes.

**Architecture:** Keep per-symbol training artifacts isolated and provenance-bound. Extend the model registry with a symbol-to-active-model map and a bundle operation that validates every candidate before mutation; preserve the existing single-model API and legacy XAUUSD pointer for compatibility. Inference resolves the requested symbol through that map and refuses unknown or invalid entries. The Actions workflow refreshes/validates approved data and trains the complete bundle in an ephemeral workspace. After all gates pass, it transfers the bundle over pinned-host SSH to a dedicated least-privilege VPS activation account and invokes only a fixed repository-owned activation command on the deployed application revision. The VPS command independently verifies the package and genuine artifact-bound trade evidence/P&L reconciliation before updating persistent registry state; unavailable evidence or credentials block the whole bundle.

**Tech Stack:** Python 3.12, pandas, pytest, YAML-parsed GitHub Actions workflows, existing `ModelRegistry`, existing approved market export pipeline.

**Spec:** `docs/superpowers/specs/2026-11-06-multi-symbol-model-promotion-design.md`

## Execution status (2026-11-06)

Implemented so far: approved-source and digest validation, isolated six-year /
two-year-OOS candidates for the eight approved symbols, candidate artifact
integrity checks, bundle completeness gating, and workflow artifact upload.
Both full-retrain workflows now also publish a deterministic review-only
candidate archive; its manifest explicitly records unauthenticated provenance
and `activation_eligible: false`. The registry supports per-symbol lookup and
all-candidate preflight before atomic bundle activation, with candidate-bound
trade-evidence references. The live inference loops, inference engine, legacy
advanced predictor, and `HOPEFXBrain` resolve mapped artifacts per symbol;
missing mappings refuse instead of falling back to XAUUSD. Five standard-library
packaging tests pass and modified Python files compile. The pytest suite and lint
remain unverified in this environment because pytest, FastAPI, and ruff are
unavailable. The VPS activation command and authenticated transport are not
implemented: genuine realized-trade evidence, fresh P&L reconciliation,
persistent VPS storage, workflow provenance, a deploy-shared lock, and bounded
serving reload verification remain prerequisites. No production promotion or
live-trading activation is claimed.

## Global Constraints

- The initial bundle contains the eight symbols with daily exports recorded in `data/approved_sources/manifest.json`; it does not claim that every member of `ml/symbol_universe.py` has approved input data.
- Every candidate must pass all existing freshness, serving provenance, statistical quality, base-rate skill, Sharpe, artifact-integrity, P&L reconciliation, and artifact-bound realized trade-evidence checks.
- Any bundle failure leaves all previously active model mappings and the legacy serving pointer unchanged.
- Missing, stale, synthetic, or unverifiable data/evidence is a refusal, never a successful zero or a bypass.
- Do not change `SIGNAL_ENGINE_SYMBOLS`, live-trading opt-ins, broker configuration, risk gates, or kill switches.
- No workflow may fabricate trade evidence, make live broker calls without an explicitly configured real evidence source, or report promotion success if registry activation did not complete.
- The retrain workflow may not call the code-deployment workflow, update the VPS checkout, or invoke arbitrary remote shell commands. VPS activation uses a dedicated `model-promotion` environment and a restricted SSH account, pinned host identity, fixed remote command, and validated bundle ID.
- The VPS refuses activation unless its deployed code revision supports the bundle schema and matches the revision recorded by the candidate workflow.
- Retraining receives no VPS credentials. A separate activation job is limited to successful scheduled/full manual runs from protected `main` and verifies authenticated workflow artifact provenance.
- Active bundles and the authoritative registry live outside the code checkout, are mounted read-only to inference services, and are committed under a host lock shared with deployments. The activation identity cannot access Docker or change application code.
- Activation is not complete until a bounded local-only serving reload succeeds and every inference process reports the new bundle. Otherwise report staged-but-not-active and preserve/restore the prior active mapping.
- Current retrain workflows do not produce authenticated candidate-specific realized-trade evidence or fresh P&L reconciliation; until those inputs exist, the workflow must refuse promotion. This is an external prerequisite, not a feature to simulate.
- Candidate artifact dependencies must be fully locked and provenance-bound before model files are accepted by the serving process; unpinned training dependencies are not a trusted model supply chain.
- No new package dependency is introduced.

---

## File map

| File | Responsibility |
|---|---|
| `scripts/ci/model_bundle.py` (new) | Load and verify the exact configured set of approved daily sources, produce deterministic per-symbol candidate descriptors, and validate bundle completeness. |
| `scripts/retrain_horizon5.py` | Continue to train one isolated symbol candidate; accept the approved symbol data schema and record source identity in candidate metadata without writing serving files. |
| `scripts/ci/gate_candidate_model.py` | Retain single-candidate quality checks and expose a bundle gate that refuses incomplete or mismatched candidate/evidence sets. |
| `ml/model_registry.py`, `ml/model_paths.py` | Add symbol-specific active lookup and all-or-nothing promotion while preserving existing APIs; resolve active model state from an explicitly configured persistent location outside the deployment checkout. |
| `ml/model_eligibility.py` | Resolve and verify the model mapped to the requested instrument rather than applying a single global model to every symbol. |
| `ml/live_inference.py`, `ml/inference_engine.py`, `ml/advanced_predictor.py`, `core/live_trading_gate.py` | Update only call sites that currently assume one global active model; keep existing refusal semantics. |
| `.github/workflows/retrain.yml`, `.github/workflows/quarterly_retrain.yml` | Refresh approved multi-symbol daily data, train isolated candidates, run bundle gates, and report blocked versus completed promotion accurately. |
| `scripts/activate_model_bundle.py` (planned, not yet created) | VPS-side fixed-purpose command: validate an immutable staged bundle ID and application revision, then invoke atomic registry promotion without accepting arbitrary commands or paths. |
| `scripts/ci/package_model_bundle.py` (new) | Build a deterministic candidate archive and transfer manifest from the already-gated candidates; no repository write or registry mutation. |
| `docker-compose.yml`, `deployments/` | Mount persistent active model state read-only in API/trading services; prevent workers from writing active state and make the configured registry path identical across serving processes. |
| VPS-owned activation wrapper and local-only reload endpoint/socket | Restrict activation to fixed bundle-ID input; serialize with deploys; request and verify bounded reload without granting Docker access. |
| `docs/runbooks/model-bundle-promotion.md` (new) | Document the dedicated SSH account, pinned host key and GitHub environment secret names, server prerequisites, replay behavior, and refusal/rollback semantics; never include secret values. |
| `tests/unit/test_model_bundle.py` (new) | Test approved source validation, configured symbol completeness, candidate identity, and failure behavior. |
| `tests/unit/test_model_registry_symbol_bundle.py` (new) | Test symbol lookup, every promotion refusal, all-or-nothing activation, and legacy registry behavior. |
| `tests/unit/test_model_eligibility_symbol_routing.py` (planned, not yet created) | Test symbol-specific inference eligibility and refusal for missing, stale, mismatched, or tampered candidates. |
| `tests/unit/test_model_bundle_activation.py` (planned, not yet created) | Test archive identity, strict bundle ID/path validation, revision mismatch, duplicate activation, and refusal without registry mutation. |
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

- [x] **Step 1: Write failing tests for symbol lookup and unknown symbol refusal**

```python
def test_active_version_for_symbol_returns_only_that_symbols_active_entry(registry_with_active_bundle):
    assert registry_with_active_bundle.active_version_for_symbol("EURUSD")["name"] == "eur_candidate"
    assert registry_with_active_bundle.active_version_for_symbol("XAUUSD")["name"] == "xau_candidate"
    assert registry_with_active_bundle.active_version_for_symbol("GBPUSD") is None
```

- [x] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_model_registry_symbol_bundle.py::test_active_version_for_symbol_returns_only_that_symbols_active_entry -q`

Expected: FAIL because the symbol-specific registry API does not exist.

- [x] **Step 3: Implement read-only symbol lookup and legacy migration view**

Read `active_models` when present. For a legacy manifest without it, expose the existing active entry only for its declared symbol(s); do not infer missing symbol coverage. Require explicit active state and symbol agreement.

- [x] **Step 4: Write failing atomicity tests for candidate and activation failures**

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

- [x] **Step 5: Run tests to confirm they fail for the expected missing behavior**

Run: `pytest tests/unit/test_model_registry_symbol_bundle.py -q`

Expected: FAIL because `promote_bundle` is absent.

- [x] **Step 6: Implement preflight-all-then-single-manifest-commit bundle promotion**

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

- [x] **Step 1: Write failing eligibility tests for per-symbol model identity**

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

- [x] **Step 2: Run the tests and confirm they fail against global active lookup**

Run: `pytest tests/unit/test_model_eligibility_symbol_routing.py -q`

Expected: FAIL because eligibility uses only `registry.active_version()`.

- [x] **Step 3: Implement symbol-scoped eligibility**

Use the exact requested symbol's registry entry and call integrity verification for that version. Do not fall back to another symbol's candidate or the legacy XAUUSD pointer when lookup is missing.

- [x] **Step 4: Update inference consumers to load the eligible entry's artifact**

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
- Create: `scripts/ci/package_model_bundle.py`
- Create: `scripts/activate_model_bundle.py`
- Create: `docs/runbooks/model-bundle-promotion.md`
- Modify: `tests/unit/test_retrain_workflow_checks_its_own_output.py`
- Test: `tests/unit/test_candidate_model_gate.py`
- Create: `tests/unit/test_model_bundle_activation.py`

**Interfaces:**
- `python scripts/ci/gate_candidate_model.py --bundle-dir DIR --expected-symbols SYMBOL,...` validates exact bundle completeness and each candidate's existing readiness checks.
- `python scripts/ci/package_model_bundle.py --bundle-dir DIR --output ARCHIVE --run-id ID` creates a deterministic, identity-bound transfer archive; it does not mutate a registry.
- `python scripts/activate_model_bundle.py --bundle-id ID` is the only supported remote activation command. It accepts no caller-supplied path, shell fragment, or candidate list; it resolves the bundle under a fixed VPS staging root, checks the deployed app revision, runs every registry gate, and exits nonzero on any failure.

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
    assert full_job.get("environment") == "model-promotion"
    assert "scp " in runs and "scripts/activate_model_bundle.py" in runs
    assert "deploy.yml" not in runs
```

- [ ] **Step 2: Run tests to verify current workflows fail the desired contract**

Run: `pytest tests/unit/test_retrain_workflow_checks_its_own_output.py -q`

Expected: FAIL because current workflows train only one symbol and do not invoke bundle promotion.

- [ ] **Step 3: Implement bundle candidate gating**

Read the approved manifest, require the exact eight-symbol set named in the design spec, run the existing single-candidate skill/Sharpe/freshness checks for each candidate, and verify exact artifact/source identities. Any missing symbol or failed per-candidate gate refuses the bundle.

- [ ] **Step 4: Add registry promotion command with fail-closed real-evidence behavior**

Load the bundle candidate manifest and registry, require candidate-bound realized trade ledgers and a fresh successful P&L reconciliation snapshot for every candidate, then call `ModelRegistry.promote_bundle`. The command must never manufacture evidence or call a real broker. Without evidence, return nonzero and leave registry bytes unchanged.

- [ ] **Step 5: Configure both Actions workflows**

Keep the existing isolated candidate directory. Refresh approved histories using the existing export utility with the exact eight daily symbols, verify the generated manifest, then train one candidate per symbol with the same six-year training / two-year OOS window. Upload diagnostics regardless of promotion readiness. After readiness passes, build and upload a deterministic review-only package; do not call registry promotion until real-evidence, authenticated provenance, and VPS activation support are implemented. Preserve read-only repository permissions unless the implementation proves a repository write is required and safe; do not add GitHub credentials or push commits from the workflow. A failed real-evidence gate must surface as promotion refused, not promotion complete.

- [ ] **Step 6: Update workflow assertions and run focused suite**

Run: `pytest tests/unit/test_retrain_workflow_checks_its_own_output.py tests/unit/test_candidate_model_gate.py tests/unit/test_model_bundle.py -q`

Expected: PASS for both workflows; workflows remain unable to claim active promotion without valid external evidence.

## Task 5: VPS-Side Fixed-Command Activation

**Status:** Not implemented. The repository has no production VPS staging root,
authenticated candidate-artifact verifier, activation identity, deploy-shared
lock accessible to that identity, or local-only reload verifier. The review
archive added in this change is deliberately not activation-eligible. Do not
mark Task 5 complete until those external contracts are provisioned and tested.

**Files:**
- Create: `scripts/activate_model_bundle.py`
- Create: `scripts/ci/package_model_bundle.py`
- Create: `docs/runbooks/model-bundle-promotion.md`
- Create: `tests/unit/test_model_bundle_activation.py`

**Interfaces:**
- `build_bundle_archive(bundle_dir: Path, output_path: Path, *, run_id: str, source_commit: str) -> dict[str, Any]` creates an archive and sidecar containing exact member paths, sizes, sha256 values, source commit, run ID, expected symbol set, and candidate artifact identities.
- `activate_bundle(bundle_id: str, *, staging_root: Path, persistent_model_root: Path, app_root: Path, registry: ModelRegistry, reload_client: ReloadClient) -> dict[str, Any]` resolves only `staging_root / validated_bundle_id`, verifies app commit and all package hashes, and calls the atomic registry method against external persistent storage. It rejects traversal, symlinks, duplicate IDs, changed hashes, wrong app revision, and missing evidence before any active-state mutation.

- [ ] **Step 1: Write failing tests for path traversal and wrong revision refusals**

```python
@pytest.mark.parametrize("bundle_id", ["../registry", "/tmp/bundle", "run with spaces", ""])
def test_activation_refuses_noncanonical_bundle_ids_without_registry_mutation(bundle_id, registry, tmp_path):
    before = registry._path.read_bytes() if registry._path.exists() else None
    with pytest.raises(ValueError):
        activate_bundle(bundle_id, staging_root=tmp_path, app_root=tmp_path, registry=registry)
    assert (registry._path.read_bytes() if registry._path.exists() else None) == before


def test_activation_refuses_candidate_for_different_deployed_revision(bundle_and_registry, monkeypatch):
    monkeypatch.setattr(activation, "current_app_revision", lambda _root: "old-revision")
    with pytest.raises(RuntimeError, match="revision mismatch"):
        activation.activate_bundle("run-123", **bundle_and_registry)
    assert bundle_and_registry.registry.active_version() == bundle_and_registry.old_active
```

- [ ] **Step 2: Run tests to confirm expected red**

Run: `pytest tests/unit/test_model_bundle_activation.py -q`

Expected: FAIL because the activation/package APIs do not exist.

- [ ] **Step 3: Implement deterministic package construction and fixed-root resolution**

Reject symlinks and paths outside the candidate directory; include only allowlisted candidate and evidence filenames. Verify archive members against the sidecar before extraction. Require a canonical run ID and source commit SHA. On VPS, extract into a newly-created directory beneath an operator-owned fixed staging root; reject reused IDs rather than overwrite any candidate.

- [ ] **Step 4: Add failing tests for missing evidence, replay, and activation failure**

```python
def test_activation_rejects_missing_real_trade_evidence_without_registry_mutation(ready_bundle_without_trades):
    before = ready_bundle_without_trades.registry._path.read_bytes()
    with pytest.raises(RuntimeError, match="trade evidence"):
        activation.activate_bundle("run-123", **ready_bundle_without_trades)
    assert ready_bundle_without_trades.registry._path.read_bytes() == before


def test_replaying_activated_bundle_is_idempotently_refused(bundle_already_activated):
    with pytest.raises(RuntimeError, match="already activated"):
        activation.activate_bundle("run-123", **bundle_already_activated)
```

- [ ] **Step 5: Run tests to confirm expected red**

Run: `pytest tests/unit/test_model_bundle_activation.py -q`

Expected: FAIL because evidence and replay checks are not implemented.

- [ ] **Step 6: Implement fail-closed VPS activation**

Verify archive, authenticated workflow provenance, all candidate/source hashes, unique expected symbols, freshness, registry promotion gates, genuine candidate-bound trade evidence, and fresh P&L reconciliation before invoking `promote_bundle`. Maintain a durable activation receipt keyed by run ID and source commit. Use a host lock shared with deploy, a single authoritative pointer in the external persistent model store, and retain the prior immutable bundle. Never update the app checkout, use Docker, call a broker, synthesize evidence, or return success unless the bounded reload succeeds and every inference process confirms the new bundle. If storage, lock, provenance verification, or reload support is absent, refuse activation before registry mutation.

- [ ] **Step 7: Keep training credentials separate and gate the activation job**

The training job has no VPS secrets. A separate job requires successful full training, `github.ref == 'refs/heads/main'`, exact run/artifact identity, and verified provenance. It runs only in the protected `model-promotion` environment. Do not trigger application deployment. If the deployed revision/schema does not support activation, fail before active-state mutation.

- [ ] **Step 8: Add runbook and workflow tests for restricted transport**

The runbook specifies a dedicated non-login SSH account with a forced-command/allowlisted remote activation executable, no TTY/port/X11 forwarding, pinned host key, and write access only to model staging and persistent registry/artifact paths. The activation identity cannot use Docker or the deployment key. The GitHub workflow's `model-promotion` environment must supply `MODEL_PROMOTION_HOST`, `MODEL_PROMOTION_USER`, `MODEL_PROMOTION_PORT`, `MODEL_PROMOTION_SSH_KEY`, and `MODEL_PROMOTION_KNOWN_HOSTS`; all are required and no values are committed. The deploy workflow and its code-deployment secrets are not invoked.

Run: `pytest tests/unit/test_model_bundle_activation.py tests/unit/test_retrain_workflow_checks_its_own_output.py -q`

Expected: PASS for strict remote invocation and blocked behavior when required environment configuration is absent. Until the VPS storage, lock, forced command, reload verifier, authenticated artifact provenance, and real per-candidate evidence/reconciliation are configured, production activation must remain refused.

## Task 6: Documentation, Safety Proof, and Delivery

**Files:**
- Modify: `docs/ai/MASTER_OUTSTANDING.md`
- Modify: `AGENTS.md`
- Modify: `CLAUDE.md`
- Modify: `docs/superpowers/specs/2026-11-06-multi-symbol-model-promotion-design.md`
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

Run secret scanning for all changed paths; resolve any findings before commit. Commit in focused slices using the repository's imperative commit convention and push only through the session progress tool. Request independent review of the final diff. Do not claim deployed runtime proof. The user authorized implementation of the path, not running activation against the production VPS; production activation remains unverified until the owner configures the restricted environment and genuine evidence exists.

## Plan self-review

- **Spec coverage:** approved dataset provenance and multi-year freshness (Task 1 and Task 4); per-symbol training and metrics (Tasks 1 and 4); registry mapping and inference (Tasks 2 and 3); artifact integrity, real trade evidence and reconciliation (Tasks 2, 4 and 5); fixed VPS transport, replay defense and persistent activation (Task 5); all-or-nothing refusal (Tasks 2 and 5); unchanged live trading and documentation (Task 6).
- **Placeholders:** none; every code or validation task names files, interfaces, assertions, commands, and expected results.
- **Type consistency:** registry methods return registry entries or bundle reports; eligibility continues to return `ModelEligibility`; source validation returns `ApprovedSource` records; all task consumers use those names consistently.
- **Operational boundary:** this implementation automates candidate evaluation and persistent registry activation only when genuine evidence already exists and the VPS is running the compatible deployed code revision with external persistent storage and a verified serving reload. The hosted Actions runner must not invent or fabricate broker/reconciliation evidence; otherwise the bundle remains blocked. It does not execute or bypass code deployment and does not enable live trading. If operator-side prerequisites are not verifiable from this repository, report them as blockers rather than claiming the VPS path is production-ready.

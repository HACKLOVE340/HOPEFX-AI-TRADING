# AI unification audit — 2026-11-08

Branch audited: `claude/hopefx-60-domain-register` at `e7945fbb` (worktree `work-audit`).
Scope: every AI component (LLM gateway and assistant, agents, memory and learning, ML signal
models, RL/PPO, decision pipeline, AI Hub and the presence), measured against the owner's goal:
**one system whose parts learn from each other, that runs honestly on CPU, with hardware optional.**

Method: static tracing from `app.py`, `core/startup_factories.py`, `core/signal_engine.py`, `api/`
and `frontend/src/App.tsx`; grep for production importers; the committed skill ledger
(`ml/component_skill_ledger.json`); the correction register; an AI-focused pytest run (§8).
No code was changed. Every figure here is a snapshot. Where a script disagrees, the script is right.

---

## 1. Executive summary

1. **The parts exist, and they are honest. Almost none of them learn, and none of them learn from
   each other.** The governance layer (experience store, component-experience bridge, OOF bundles,
   skill ledger, experiment tracker, improvement ledger) is well built and fails closed. Nothing
   closes the loop: labelled examples are written and **no trainer reads them**.
2. **There is no measured predictive skill in production.** Of 28 components in
   `ml/component_skill_ledger.json`, 27 weigh 0.0. The exception is `SMCICTStrategy` at 0.0026
   (accuracy 0.5703 against a 0.5658 majority baseline). The active XGBoost artifact is refused by
   the freshness gate (`MODEL-166-DAYS-OLD`). `lstm_signal.pt` now exists and scores 52.2% OOS
   (p=0.12, not significant). The PPO artifact has
   no out-of-sample record. `AdvancedAIEnsemble`, `RobustPredictor` and `MLPipeline` are untrained.
3. **No fakery was found on the backend AI paths.** The grep for unseeded `random` and `np.random`
   in `api/`, `ai/`, `core/signal_engine.py`, `core/decision`, `strategy` and `brain` came back empty.
   The assistant's offline reply is labelled `mode="offline"`. The presence uses no `Math.random`,
   and only reconnect jitter in `useWebSocket.ts:498` does. The danger is not fake numbers. It is
   **unwired real machinery that reads as running**.
4. **The CPU-only promise can be kept.** scikit-learn 1.9, numpy 2.5 and onnxruntime 1.29 are
   installed. Every model-gated capability can be backed by a small model trained here on repo data
   (§6). The quality will be modest and must be reported as modest.
5. **Branches:** nothing on another branch is worth bringing over except one optional
   error-message line. **PR #409 (`main` → `arena/340fc2bc`, +940,598/−138,872 across 2,982 files)
   must not be merged** (§3).

---

## 2. Inventory

Key to the columns. **Prod caller** is the importer outside its own package and outside tests.
**Runs?** means it is reached on a default deployment. **Fakes?** means it shows invented values as
real.

| Module | Purpose | Prod caller | Runs? | Fakes? | Status |
|---|---|---|---|---|---|
| `ai/gateway/` (chain, adapters, budget, breakers, vendors) | One routed LLM path: hosted vendors, Ollama, egress policy, spend ceilings | 21 importers (`api/chat.py`, `ai/assistant/*`, strategy generator) | Yes. Hosted vendors stay blocked until a superadmin saves the egress policy (§A22) | No | Solid |
| `ai/local_model.py` | Starts and probes Ollama at startup, off by default | 6 | Only with `LOCAL_MODEL_TIER` set and Ollama installed | No. `is_ready()` probes the server | Solid. Needs a no-Ollama CPU fallback (§6) |
| `ai/assistant/service.py`, `agentic.py`, `caller.py`, `proactive.py` | Chat, 5 read-only tools through `ToolBus`, proactive risk notices | `api/chat.py`, `api/brain*` | Yes | No. The offline reply is labelled (`service.py:425-434`) | Solid. Answers offline when there is no model |
| `ai/agent/registry.py`, `loop.py`, `credentials.py`, `a2a.py` | Agent specs, approval, credentials, signed messaging | `run_loop` is used by the assistant without `agent_id` | Registry is empty, so the spec path is dead | No | Built, not adopted |
| `ai/memory/*`, `api/ai_memory.py` | Governed user memory with proposals | 12 | Yes | No | Solid |
| `ai/learning/experience_store.py` (`DurableExperienceStore`) | Append-only tenant-scoped events and labels | `core/signal_engine.py:2435`, `api/ml_ops.py:234/283/324/422`, `ai/assistant/service.py:499/602` | Yes, it writes | No | **Write-only.** Nothing trains from it |
| `ai/learning/component_experience.py` | Records LLM, ML and RL outputs, feedback and `LabeledComponentExample` | `api/ml_ops.py:590`, `ai/assistant/service.py:489/596`, `api/chat.py:339` | Yes, it writes | No | **`LabeledComponentExample` has no consumer** (grep outside `ai/learning` and tests is empty) |
| `ml/shared_learning.py` | Purged walk-forward OOF ML predictions for the RL observation, hash-bound | `ml/rl_agent.py:117/926`, `scripts/generate_shared_learning_bundles.py` | Only offline, by script | No | Good. This is the only real ML→RL bond |
| `ml/shared_candidate_serving.py`, `api/ml_ops.py` | Reviewed, revocable candidate suggestions | `api/ml_ops.py` | API only | No | Its signal-engine sink is never wired (P1-2) |
| `ml/component_skill.py` + ledger | Weight = measured OOS skill over base rate | 7 | Yes | No | Honest. It weights 27/28 components at 0 |
| `ml/inference_engine.py`, `ml/live_inference.py` | Live inference with staleness and drift gates | 14 / 7 | Yes, and it **refuses**, because the model is stale | No | Correct refusal. Needs a current model |
| `ml/continuous_learning.py` (2,100 LOC) | Drift-triggered retrain pipeline with gates | `core/startup_factories.py`, `api/ml_ops.py` | Startup-wired, gated | No | Retrains the XGB family only. Does not read the experience store |
| `ml/online_learner.py`, `research/pipeline/online_learning.py` | Partial-fit learners from fills | `startup_factories.py:3274` | Only with `FEATURE_ONLINE_LEARNING` | No | Not persisted, no OOS record (ledger) |
| `ml/rl_agent.py`, `ml/train_rl_nuclear.py`, `ml/rl_models/nuclear_decision_ppo.zip` | PPO decision policy | `api/ml.py:1439/2098` (control endpoints only) | Not in the decision path | No | No OOS record. Weight 0 |
| `ml/lstm_signal_layer.py` | LSTM signal | 2 | **Artifact now exists** (`lstm_signal.pt`, trained by `ml/train_lstm_signal.py`) | No | Live but not significant: 52.2% OOS, p=0.12 (n=757). See `docs/ai/DATA_AND_MODELS.md` |
| `ml/advanced_ai.py`, `ml/robust_predictor.py`, `ml/pipeline.py` | Ensembles and pipelines | 0 / ledger-only | Untrained. Return neutral or raise | No (weighted 0) | Dead code candidates |
| `core/signal_engine.py`, `core/decision/HOPEFXDecisionEngine.py` | Signal → grade → score gate → risk → OMS | `app.py` startup | Yes, with execution off unless `ENGINE_AUTOSTART` and `SIGNAL_ENGINE_AUTO_TRADE` are set | No | Correct gates |
| `strategy/` (HybridEnsemblePredictor) | XGB + LSTM + RL blend | `core/signal_engine.py:86-107` | Partly. XGB is refused, LSTM is absent, RL has no record | No | Effectively empty |
| `ai/evals/*`, `ai/annotation`, `ai/redteam` | Evaluations, kappa, fairness, jailbreak heuristics | 4 (evals) | Library only | No | No platform data run yet |
| `ai/improvement`, `ai/skills_learning`, `ai/discovery` | Governed self-improvement records | 1 / 0 / 0 | No caller | No | Records only |
| `ml/experiment_tracker.py` | Hash-chained run ledger, `promotion_eligible` | scripts | Offline | No | Should be the one promotion ledger |
| `ml/governed_training`, `ml/finetune`, `ml/pretraining`, `ml/distributed` | Training contracts | 0 | Always `TrainerUnavailable` | No (refuse honestly) | Contract only (§6) |
| `ai/vision`, `ai/video`, `ai/perception`, `ai/compute` | Vision contracts, tracker, planners | vision: 5. Others: 0 | Detect and OCR refuse | No | Contract only (§6) |
| `ai/frameworks/` | 20 framework adapters behind `GovernedToolset` | 0 | Only onnxruntime is installed | No | Adapters only |
| `ml/research`, `ai/frontier`, `ai/swarm`, `ai/causal`, `ai/neurosymbolic`, `ai/graph`, `ai/forecast`, `ai/reasoning`, `ai/deliberation`, `ai/planning` | Research methods on synthetic data | 0 (AST tests forbid trading imports) | Tests only | No | Library. Unbonded |
| `ai/awareness`, `ai/debate`, `ai/council` | Watchers, evidence debate | `startup_factories.py:946/983`, `api/safe_agent_platform.py:1325` | Yes | No | Wired |
| Frontend `src/hub/*` (PresenceCore, headModes, speechBus, PresenceAnywhere) | The AI presence | `App.tsx:772`, `pages/AICore.tsx:408` | Yes, for **superadmins only** | No | See §7 |

---

## 3. Branch and PR findings

The branch was fetched on 2026-11-08 and has 10 remote branches. Each was diffed three-dot
against this branch, restricted to the AI paths (`ai/ ml/ strategy/ core/decision core/signal*
frontend/src/hub api/*ai*|chat|brain|ml`).

| Branch / PR | Commits not here | AI files differing | Verdict |
|---|---:|---:|---|
| `main` | 650 (history diverged; this branch is 46 ahead of `main`) | 0 | Nothing to bring. This branch is the AI superset |
| `codex/scale-concurrency-20261013` (PR #396 base) | 647 | 0 | No AI content |
| `chore/regenerate-lockfile` (PRs #411, #396) | 630 | 0 | Lockfile only. Not an AI concern |
| `arena/d4139f7a-…` (PR #412 → main) | 1 | 1: `ai/learning/experience_store.py` | **Optional.** It appends the guardrail label to `ExperienceValidationError`, never the value. That is small and harmless. If it is taken, add a test that the secret value is absent from the message. The rest of #412 is ADR/doc reconciliation |
| `arena/340fc2bc-…` / `340` | 1 | 0 | No AI content |
| **PR #409 `main` → `arena/340fc2bc`** | — | — | **DANGEROUS. Do not merge.** `git diff --shortstat`: 2,982 files, +940,598 / −138,872. It is a reverse merge of the whole of `main` into an agent branch and would re-import superseded trees |
| `gh-pages` | 50 | 0 | Docs site |
| `claude/arena-60-domain-register`, `d41` | 0 | 0 | Already contained |

The branch named "arena" here is an agent's working branch. It is not a product name, and nothing
should be named after it.

---

## 4. Defects, ranked

### P0: blocks "the AI works at all"

- **P0-1. No current model, so inference refuses.** `python scripts/correction_register.py --id
  MODEL-166-DAYS-OLD` is open. `ml/inference_engine.py` correctly blocks with
  `STALE_MODEL_BLOCK=true`. Every downstream AI signal is therefore neutral. Do not loosen the gate.
  Retrain and register (WP-1).
- **P0-2. The loop is open: labels are recorded and never trained on.** `LabeledComponentExample`
  (`ai/learning/component_experience.py:94`) has no reader outside `ai/learning/` and tests.
  `ml/continuous_learning.py` retrains only from price features and never reads
  `DurableExperienceStore`. The whole "learn from each other" requirement rests on this missing edge.

### P1: wired wrong, or dead while appearing alive

- **P1-1. 27 of 28 prediction components have weight 0.** See `ml/component_skill_ledger.json`.
  `HybridEnsemblePredictor` (`core/signal_engine.py:86-107`) blends three legs, and all three are
  absent or refused.
- **P1-2. ~~The shared RL advisory can never fire.~~ FIXED (WP-6).** `core/startup_factories.py`
  now registers an `init_shared_rl_advisory` component (`shared_rl_advisory`) that calls
  `core/shared_rl_advisory_wiring.py::wire`, which assigns `app_state.shared_rl_context_provider`
  and `shared_rl_advisory_sink` when `SHARED_RL_ADVISORY_ENABLED` AND
  `SHARED_RL_ADVISORY_TENANT_ID` are both set. Still recommendation-only (no order path) and off
  by default. `pytest tests/unit/test_shared_rl_advisory_is_wired.py`.
- **P1-3. PPO is outside the decision path and has no OOS record.** It is reachable only through
  control endpoints (`api/ml.py:2098`, `api/superadmin/ml_ai.py:580`). The `RLAgent` row of the
  ledger reads "no out-of-sample directional record".
- **P1-4. ~~The agent registry is empty.~~ FIXED (WP-13).** `ai/agent/specs/chat.py::ensure_chat_agent`
  registers `hopefx.assistant.chat` (owner `platform:assistant`, approver
  `platform:agent-governance`, READ-ONLY tools only) at startup and lazily from the chat path; every
  live `run_loop` call in `ai/assistant/agentic.py` and the retrieval fallback now passes its
  `agent_id`, so a tool outside the spec is denied. The registry is still empty for every OTHER
  component -- this is one registered agent, not a general wiring of `AgentSpec` governance across
  production. `pytest tests/unit/test_agent_registry.py tests/unit/test_agent_loop_consults_registry.py
  tests/unit/test_chat_agent_is_governed.py`.
- **P1-5. Untrained models still sit in the tree.** `AdvancedAIEnsemble` returns direction 0 for
  every input. `RobustPredictor` and `MLPipeline` raise "not trained/fitted". `LSTMSignalLayer` has
  no artifact. They are weighted 0, which is honest, but they inflate the component count and invite
  re-wiring.

### P2: missing pieces of the unified system

- **P2-1. There is no CPU language model when Ollama is absent.** The assistant degrades to a canned
  offline reply (`ai/assistant/service.py:376-434`). That is honest, but the platform then has no
  generative capability at all.
- **P2-2. The capability contracts have no backing model.** `ml/governed_training`, `ml/finetune`,
  `ml/pretraining`, `ai/perception` and `ai/frameworks` (except onnxruntime) have 0 production
  importers and always refuse.
- **P2-3. There are two promotion ledgers.** `ml/model_registry.py` / `registry.json` and
  `ml/experiment_tracker.py::promotion_eligible` do not share one champion/challenger decision.
- **P2-4. Assistant feedback stops at the store.** `api/chat.py:339` →
  `record_component_experience_feedback` records thumbs and corrections. There is no
  retrieval/rerank or prompt-selection learner that uses them.
- **P2-5. Learning modules run on no platform data.** The research modules (`ai/fewshot`,
  `ml/label_efficiency`, `ai/forecast`, `ai/causal` and others) are tested on synthetic data only.
  Several are exactly the learners the loop needs (active learning, conformal intervals, reward
  model).

### P3: hygiene

- **P3-1. A stale comment.** `frontend/src/hub/PresenceAnywhereMount.tsx:133-134` says the mount is
  rendered for every authenticated user and that `_VIEWER_ROLE = "admin"`. The code says
  `superadmin` (`api/ai_core.py:57`), and `App.tsx:772` gates the mount on `isSuperAdmin`.
- **P3-2. An optional message change on PR #412** (§3).
- **P3-3. The AI test suite cannot run in a plain environment** (§8). Without `pytest_asyncio`,
  `aiohttp`, `xgboost` and alembic, 50 tests fail with collection or import errors on Python 3.13.
  This is environmental, not a code defect, but it hides real regressions.

---

## 5. Learning-loop gap analysis

### What is shared today

```
market bars ──► ml/shared_learning.py (purged walk-forward OOF ML probs, hash-bound)
                     └──► ml/rl_agent.py observation (ml_probability_up, entropy)   [offline script only]
signal engine ─► DurableExperienceStore (core/signal_engine.py:2435)               [write only]
assistant ─────► ComponentExperienceBridge + feedback (service.py:489/596, chat.py:339) [write only]
ml_ops API ────► candidate manifests → SharedCandidateServingAdapter               [API only; engine sink unwired]
all components ─► component_skill ledger (OOS skill vs base rate)                  [measured offline, weights 0]
```

### What a single governed loop needs, and what is missing

| Stage | Exists | Missing |
|---|---|---|
| 1. Capture each component's output with provenance | `ComponentExperienceBridge`, `DurableExperienceStore` | RL and LLM-strategy outputs are not captured in the decision path |
| 2. Resolve the outcome (verified label) | `ai/forecast` OutcomeLedger (synthetic), forward-return labelling inside `shared_learning` | **An outcome resolver** that labels stored decisions with realised forward returns or fills after the horizon. It needs a verifier other than the producer, as `ai/skills_learning` already requires |
| 3. Build a training-candidate dataset per consumer | `shared_learning` (ML→RL only) | **A dataset builder** from `LabeledComponentExample` to per-consumer views: ML features + LLM/RL views as features; RL reward shaping from verified outcomes; assistant rerank pairs from feedback (Bradley-Terry exists in `ml/label_efficiency`) |
| 4. Train a challenger on CPU | `continuous_learning` (XGB only), `ml/research` numpy learners | A trainer registry: one CPU trainer per consumer, all recorded in `experiment_tracker` |
| 5. Evaluate on held-out, purged data against the incumbent | `ml/oos_skill.py`, `leakage_safe_evaluation.py`, `component_skill.skill_weight` | **One `evaluate_challenger(incumbent, challenger, holdout)`** that reuses `skill_over_base_rate_check` and refuses an overlap between holdout and training |
| 6. Promote only when it wins | `promotion_eligible`, `registry.json` with sha256-bound age | Promotion must update `component_skill_ledger` weights **and** `registry.json` atomically, with a human approver other than the proposer (`ai/improvement` pattern) |
| 7. Serve and feed back | `component_skill.aggregate`, signal engine | Wire the advisory sink (P1-2). Make the aggregate the single blend that `HybridEnsemblePredictor` defers to |

**The bond rule.** Components share *verified outcomes and labelled datasets*, never optimizer
weights. Each consumer trains its own model, and only measured held-out skill changes its weight.
`docs/ai/SHARED_ML_RL_TRAINING.md` already states this. The work above implements it.

---

## 6. CPU model plan per capability

The constraints: pip works, HuggingFace weight downloads do not, and the only data is repo data or
generated data. Installed today are scikit-learn, numpy and onnxruntime. torch, xgboost and
transformers are absent.

| Capability (currently refuses) | CPU model trainable here | Honest expected quality | Hardware / weights would add |
|---|---|---|---|
| XAUUSD direction (inference engine) | `HistGradientBoostingClassifier` or logistic regression on `ml.cached_series` (≥ `CLEAN_SINCE` 2020) with purged walk-forward; xgboost via pip if wanted | Near base rate: AUC ≈ 0.50–0.55. The ledger shows the best strategy at 0.5703 accuracy against a 0.5658 baseline. Report the skill, not "AI" | More data and intraday feeds beat GPUs here |
| RL decision policy (PPO) | `stable-baselines3` + `gymnasium` CPU via pip on the D1 env, or a numpy tabular/linear policy over the `shared_learning` observation | Must beat buy-and-hold and flat after costs on a held-out period. Expect it not to; record that | GPU only speeds up the search |
| LSTM signal | Skip. A sklearn MLP or a numpy GRU on daily bars is the CPU equivalent | Same as the direction model | A torch GPU LSTM on tick data |
| Assistant LLM with no Ollama | (a) `llama-cpp-python` via pip **cannot get weights** (no HF), so it is unusable without operator-supplied GGUF; the `scripts/import_unsloth_gguf.py` path stays. (b) A **retrieval-composer**: TF-IDF/BM25 over `platform_facts.md`, `platform_pages.json` and docs, with templated answers that cite sources, labelled `mode="retrieval"` | Answers platform and how-to questions with citations. No open-ended generation. It must say so | GGUF weights (operator-supplied) + Ollama/llama.cpp. A GPU allows 7B+ |
| Assistant rerank / feedback learning | Bradley-Terry from `ml/label_efficiency` over feedback pairs to rerank retrieval | Measurable with recall@k/MRR (`ai/evals/memory_eval.py`) | — |
| News / NLP | `ai/nlp/extract.py` rules + sklearn TF-IDF + linear sentiment trained on labelled headlines (must be labelled locally) | Small; depends on the labels | Sentence-embedding weights |
| Vision: chart-image checks, OCR | `check_chart_image` already works. OCR via `pytesseract` needs the system tesseract binary (apt, not HF). A small sklearn digit/glyph classifier on generated chart renders | Readable axis numbers from synthetic renders. Unreliable on photos | A vision model (weights) |
| Perception: detection/tracking | IoU + Kalman tracker exists. A HOG + linear SVM detector trained on generated shapes | Toy-grade. Label it so | YOLO-class weights + GPU |
| Video | Scene-change detection exists. A per-frame features + sklearn classifier | Segment-level only | A video model |
| Fine-tune / QLoRA / instruction tuning | Not meaningful without base weights. `TrainerUnavailable` stays the honest answer. Offer a "fine-tune" of the retrieval composer (rerank weights) | — | Base weights + GPU (peft/bitsandbytes) |
| Pretraining | A character-level n-gram or a tiny numpy transformer on repo docs, as a demonstrator only | Perplexity is reportable, usefulness is nil. Keep it labelled `kind="research"` | Cluster |
| Image/video generation | `ai/creative` (SVG/MIDI/Markov) already. No diffusion without weights | — | Diffusion weights + GPU |
| `ai/frameworks` adapters | onnxruntime: export the sklearn models via `skl2onnx` (pip) and serve through the manifest-verified loader | Same accuracy, faster serving | TensorRT on GPU |

Rule for all rows: a capability without a trained, evaluated model **refuses or labels itself**.
It never shows a placeholder as a result.

---

## 7. AI presence

Frontend dependencies are not installed, so the requested vitest run could not run here. Run
`cd frontend && npm ci && npx vitest run src/test/the_head*.test.ts
src/test/the_head_everywhere_hears_the_voice.test.ts` to get the figures.

1. **Superadmins only.** `App.tsx:772` mounts `PresenceAnywhereMount` only for
   `isSuperAdmin(hubUser.role)`. Traders never see the presence on any page. That may be a
   decision, but it contradicts the "AI presence across the platform" goal and the stale comment
   at `PresenceAnywhereMount.tsx:133`.
2. **`refused` has no backend producer.** `signalsFromPresence` defaults it to false
   (`headModes.ts:372`), and no backend source feeds it. Refusals live in `ai/ledger/decisions.py`,
   but no endpoint pushes them to the presence. The `refusing` mode is therefore reachable only
   through the review surface's `force`.
3. **The same gap for `visionLive` and `reactedWithinMs`.** They are only props
   (`PresenceCore.tsx:794-795`), and nothing measured supplies them on `PresenceAnywhere`. The
   `detection` and `reaction` modes are effectively dormant.
4. **Risk headroom reaches only one page end to end.** `AICore.tsx:411`
   (`p?.risk.value.headroom`) supplies it, and `PresenceAnywhereMount.tsx:179` uses a measured
   value when available. Other pages show `null` with "not measured", which is honest but means
   `worried`/`panicking` fire only where the measurement is plumbed.
5. **Speech is shared correctly.** `speechBus.ts` is used by both `PresenceAnywhere.tsx:136` and
   `PresenceAnywhereMount.tsx:167`, which closes the old shut-mouth defect.
6. **The presence does not reflect learning.** No head mode or panel reads the component-skill
   ledger, the training state or the promotion events. The "one system" view would show which
   models are learning, their measured skill, and what was refused.
7. **The `AIHubThreeScene.tsx:123-131` particle field** uses a local seeded `random()`. It is
   decorative and not presented as data, so it is acceptable, but it should stay labelled as
   decoration.

---

## 8. Test run (2026-11-08, Python 3.13.18; production is 3.12)

Command: `python3 -m pytest -q -p no:cacheprovider --noconftest -o addopts="" <29 AI test files>`
over shared_learning, component_experience, component_skill, shared_candidate, experience_store,
durable_tasks, ai_frameworks, vision, finetune, pretraining, compute, agent registry/loop,
improvement, skills_learning, experiment_tracker, rl_agent, online_learner, inference_engine,
research_numpy, the assistant and the 60/320 registers.

**Result: 594 passed, 50 failed, 3 skipped.** The failures group by cause:

- 14 × `ModuleNotFoundError: aiohttp`. `test_the_assistant_can_look_things_up.py` and
  `test_every_ai_surface_routes_through_the_chain.py` fail on it.
- 4 × `xgboost` not installed (`test_online_learner.py`).
- 1 × `alembic.migration` (`test_shared_learning_store.py`).
- `test_inference_engine.py` long/short/stale: an assertion comes back `neutral`. The cause is
  consistent with the stale-model gate and the missing xgboost, and was not re-run under 3.12.
- The remainder depend on fixtures in `tests/conftest.py`. Running with conftest is impossible here
  because `pytest_asyncio` is missing.

Re-run in the project venv on 3.11 **and** 3.12 before treating any of these as code defects.

---

## 9. Build plan: independent work packages

Each package owns disjoint files, so they can run in parallel. Each one follows the repo rules: a
failing test first, and proof by execution. Packages 1–4 are prerequisites for "learn from each
other". Packages 5–8 can start immediately.

| WP | Goal | Files it owns (new or edited) | Tests | Acceptance |
|---|---|---|---|---|
| **WP-1 Current model** | Retrain and register a current CPU direction model | `scripts/retrain_model_bundle.py` (run), `ml/saved_models/registry.json`, `model_checksums.json` | existing `ml.verify_model`, `correction_register --id MODEL-166-DAYS-OLD` | The register closes. Inference stops refusing. Measured skill is recorded in the ledger, even if it is 0 |
| **WP-2 Outcome resolver** | Label stored decisions and component outputs with realised outcomes after the horizon | new `ai/learning/outcomes.py` | new `tests/unit/test_outcome_resolver.py` | No label before the horizon. The verifier differs from the producer. Idempotent. Tenant-scoped |
| **WP-3 Dataset builder** | `LabeledComponentExample` → per-consumer candidate datasets (ML features, RL reward, assistant rerank pairs), hash-bound | new `ml/loop/datasets.py` | new `tests/unit/test_loop_datasets.py` | Purged chronological split. Content hashes recorded. No overlap between holdout and train |
| **WP-4 Challenger evaluation and promotion** | One `evaluate_challenger` + `promote` that updates the skill ledger and registry atomically, approved by a non-proposer | new `ml/loop/promotion.py`; adapter edits in `ml/component_skill.py` only | new `tests/unit/test_loop_promotion.py` | A challenger that loses is refused with a reason. A winner changes its weight. Every decision is in `experiment_tracker` |
| **WP-5 CPU trainers** | sklearn direction trainer; PPO via `stable-baselines3` CPU **or** a numpy linear policy over `shared_learning` observations | new `ml/loop/trainers/{direction,rl_policy}.py`; `requirements-cpu.txt` | new `tests/unit/test_loop_trainers.py` (synthetic + repo D1) | Trains in under 10 minutes on CPU. Writes an artifact + manifest. Never activates |
| **WP-6 Wire the RL advisory** | Assign `shared_rl_context_provider` / `shared_rl_advisory_sink` at startup behind the flag | `core/startup_factories.py` (one new factory) | new `tests/unit/test_shared_rl_advisory_is_wired.py` (fails on today's tree) | Flag on + approved manifest → advisory delivered. Flag off → nothing. Never places an order |
| **WP-7 Retrieval assistant on CPU** (done 2026-11-08, see MASTER_OUTSTANDING) | `mode="retrieval"`: BM25 over the platform facts, pages and docs, with cited answers when no model is reachable | new `ai/assistant/retrieval.py`; one branch in `ai/assistant/service.py::offline_reply` | new `tests/unit/test_retrieval_assistant.py` | Answers cite their sources. Unknown questions say so. Labelled not-a-model in `/api/chat/status` |
| **WP-8 Feedback reranker** (built 2026-11-08; off until real feedback) | Bradley-Terry reranker from chat feedback over retrieval results | new `ai/assistant/rerank.py` (uses `ml/label_efficiency`) | new `tests/unit/test_feedback_rerank.py` | recall@k/MRR improve over unranked on held-out feedback, measured with `ai/evals/memory_eval.py` |
| **WP-9 Presence: real signals** | Backend endpoint for recent refusals + loop state; feed `refused`, skill and training state into `signalsFromPresence` | new `api/ai_presence_signals.py`; `frontend/src/hub/presenceSignals.ts` (new); `PresenceAnywhereMount.tsx` | new pytest + `src/test/the_head_reads_refusals.test.ts` | `refusing` fires from a real refusal. No `force` in production. A missing measurement shows as `null`, never a default |
| **WP-10 Presence for all roles (owner decision)** | Decide whether non-superadmins see the presence; fix the stale comment | `frontend/src/App.tsx:772`, `PresenceAnywhereMount.tsx` | vitest render as a trader | It matches the owner's decision. No 403 noise |
| **WP-11 ONNX serving** | Export the WP-5 sklearn models via `skl2onnx` and load them through the manifest-verified onnxruntime adapter | `ai/frameworks/onnx*` adapter; `requirements-frameworks.txt` | extend `test_ai_frameworks.py` | Predictions match sklearn within 1e-6. A tampered manifest is refused |
| **WP-12 Prune untrained components** | Retire or quarantine `AdvancedAIEnsemble`, `RobustPredictor`, `MLPipeline` and the LSTM leg from the hybrid blend | `ml/advanced_ai.py`, `ml/robust_predictor.py`, `ml/pipeline.py`, `strategy/` hybrid | ledger re-measure | The ledger lists them as retired. No caller breaks. This needs an ADR, because the repo rule is "weight 0, do not delete" |
| **WP-13 Agent registry adoption** (done 2026-11-08) | Register the chat orchestrator as an approved `AgentSpec` and pass `agent_id` from the assistant | `ai/agent/specs/chat.py` (new); one line in `ai/assistant/agentic.py` | `test_agent_loop_consults_registry.py` + new | Unapproved → refused. Tool outside the spec → denied and recorded |
| **WP-14 Test environment** | A documented AI-test env with `pytest_asyncio`, `aiohttp`, `xgboost` and alembic for 3.11/3.12 | `requirements-dev.txt` (verify only), CI job | the same 29 files | 0 environment failures on 3.11 and 3.12 |

Dependency order: WP-1 → WP-5 → WP-4. WP-2 → WP-3 → WP-4. WP-4 → WP-9's skill display. Everything
else is independent.

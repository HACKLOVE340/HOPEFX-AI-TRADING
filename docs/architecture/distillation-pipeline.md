# Distillation and LoRA fine-tune pipeline (toy-tested)

Status: plan validation and numpy math, unit-tested on SYNTHETIC toy models.
**Nothing real is distilled or trained here.** No teacher generation, no model
download, no GPU, no torch/transformers; real runs are GPU-gated and happen later.
Additive: nothing in `app.py`, chat or trading imports `ml/distill`, and it never
touches risk, staleness, drift or kill-switch code.

Goal: move what larger open-weight teachers know into the owner's smaller
student tiers (S/M/L in `docs/architecture/model-tiers.md`).

| Module | What it is |
|---|---|
| `ml/distill/plan.py` | `DistillPlan.validate()` and `to_approved_job()`. Refuses: licence not Apache-2.0/MIT (unknown refused), manifest `distillation_eligible=False`, non-open-weights or hosted-API teachers (`anthropic/…`, URLs), unpinned revision, datasets not `can_train`, approver absent or equal to proposer, missing/non-finite budget cap, XL student, and in logit mode any tokenizer hash or vocab mismatch. `ApprovedJobSpec` mirrors `ai.gateway.gpu_launcher.ApprovedJob` field for field (a test builds the real `ApprovedJob` from it); it starts nothing and the launcher stays off unless `TIER_LAUNCHER_ENABLED=true`. |
| `ml/distill/dataset.py` | `DistillDatasetBuilder`: per-record provenance (source asset id + sha256, teacher id + pinned revision, generation params, seed); dedupe by content hash; refuses any prompt whose hash is in the frozen held-out eval set (takes hashes, does not import the eval harness; empty set refused); every field passes an injected secret scanner. |
| `ml/distill/losses.py` | `alpha*T^2*KL(teacher_T‖student_T) + (1-alpha)*CE`, with analytic gradient checked against finite differences. |
| `ml/distill/toy_train.py` | Fixed 32-unit toy teacher, 6-unit student, synthetic data. `run_recorded` writes the run to `ml/experiment_tracker.py`; it never approves. |
| `ml/distill/lora_plan.py` | `LoraPlan` (rank, alpha, target modules, 4-bit flag) validated; `run_lora` always raises `TrainerUnavailable` (the `ml.governed_training` class). Records nothing. |

## Why cross-family needs text-level distillation

Logit distillation compares the teacher's and student's next-token distributions
position by position, so both must index the same vocabulary. The Qwen3 family
shares one tokenizer (vocab 151,936) from 4B to 235B, so logit mode is possible
inside it; the plan refuses logit mode unless tokenizer hash and vocab size
match. Across families the vocabularies differ and only text-level distillation
works: the teacher's generated text becomes ordinary supervised data for the student.

## Boundaries and wiring

* `ml` may not import `ai`: the knowledge-asset rule is asked of
  `ml.training_clearance.can_train` (fail closed until `ai.knowledge` registers
  its policy), and the secret scanner is injected -- production callers pass
  `ai.guardrails.output.scan_output`. The held-out hashes use `prompt_hash`
  (NFC, whitespace-collapsed, lower-cased sha256) or a raw sha256 of the prompt.
* Nothing here registers, promotes or activates a model (a test patches
  `ModelRegistry.promote` and `PromotionDesk.promote` to raise and greps the
  sources). Promotion stays with `ml/loop/promotion.py` and its gates.
* **A distilled student is evaluated by the held-out eval harness before
  anything is promoted.** Toy accuracy here says the loss and plumbing work; it
  says nothing about any real model.

## Measured (toy only)

Teacher-agreement on 3,000 held-out synthetic rows, T=3, three arms over 8 seeds
(mean): 60 rows with hard labels **0.793**; the same 660 rows with hard
(teacher-argmax) labels **0.863**; the same 660 rows with distillation
**0.880**. So most of the gap to the small baseline is simply that the teacher
labelled more rows, which is the real-world benefit of having a teacher. The part
attributable to soft targets alone is the matched comparison, about 0.017 on
average (distilled ahead on every seed, smallest about 0.009) -- small. The tests
assert distilled vs 60-row hard (mean >= 0.04, min > 0.02) and distilled vs
matched hard (mean >= 0.01, min > 0) over 6 seeds. None of this says anything
about a real model, tokenizer or task.

**Hosted-API teachers.** `teacher_source_kind` has no default and must be
`open_weights`; `anthropic/`, `claude`, `openai/` owners and hosted model names
are refused by name in both the plan and the dataset builder, so
`openai/gpt-oss-*` (open weights) is refused too until the owner decides
otherwise. No model manifest package existed when this was written; eligibility is
an explicit parameter and the licence allowlist alone can never be widened by it.

Tests: `pytest --noconftest tests/unit/test_distill_pipeline.py`

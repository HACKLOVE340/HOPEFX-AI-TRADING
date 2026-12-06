"""ml/distill: governed distillation PIPELINE, toy-tested. Nothing real trains; nothing is registered."""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from ai.gateway.gpu_launcher import ApprovedJob, GpuLauncher
from ai.gateway.tiers import TierRegistry
from ai.guardrails.output import scan_output
from ai.knowledge.registry import Asset  # also registers the can_train policy with ml.training_clearance
from ai.knowledge.sources import LicenceReview, Source, SourceType
from ml.distill import dataset as ds
from ml.distill import losses, lora_plan, plan as pl, toy_train
from ml.experiment_tracker import ExperimentStore
from ml.governed_training.contract import DatasetNotTrainable, TrainerUnavailable

ROOT = Path(__file__).resolve().parents[2]
T0 = datetime(2030, 1, 1, tzinfo=UTC)
SHA = "a" * 40


def _asset(aid: str, *, training: bool = True) -> Asset:
    from ai.knowledge.lifecycle import AssetState

    src = Source(
        id=f"src-{aid}",
        provider="p",
        canonical_url="https://example.invalid",
        source_type=list(SourceType)[0],
        owner="owner",
        retrieval_allowed=True,
        training_allowed=training,
        licence_review_status=LicenceReview.APPROVED,
    )
    return Asset(aid, src, hashlib.sha256(aid.encode()).hexdigest(), None, None, T0, state=AssetState.APPROVED)


TOK = pl.TokenizerInfo(sha256="b" * 64, vocab_size=151_936)


def _plan(**kw) -> pl.DistillPlan:
    base = dict(
        plan_id="p1",
        teacher_repo="Qwen/Qwen3-32B",
        teacher_revision=SHA,
        teacher_licence="Apache-2.0",
        student_model_id="hopefx-s-1",
        student_tier="S",
        mode="logit",
        prompt_set_id="prompts-v1",
        data_assets=(("prompts-v1", _asset("a1")),),
        budget_cap=50.0,
        proposer="alice",
        approver="bob",
        teacher_source_kind="open_weights",
        teacher_tokenizer=TOK,
        student_tokenizer=TOK,
    )
    base.update(kw)
    return pl.DistillPlan(**base)


# ---------------------------------------------------------------- plan.py
def test_valid_plan_passes_and_digest_is_stable():
    p = _plan()
    p.validate()
    assert p.digest() == _plan().digest()
    assert p.digest() != _plan(budget_cap=51.0).digest()


@pytest.mark.parametrize("licence", ["GPL-3.0", "llama3", "", "unknown", "CC-BY-NC-4.0", "apache-2.0-with-extra"])
def test_unknown_or_restrictive_licences_are_refused(licence):
    with pytest.raises(pl.PlanError, match="licence"):
        _plan(teacher_licence=licence).validate()


def test_mit_and_apache_are_accepted_case_insensitively():
    assert pl.normalise_licence("MIT") == "mit" and pl.normalise_licence(" apache-2.0 ") == "apache-2.0"
    assert _plan(teacher_licence="MIT").validate() is None
    assert _plan(teacher_licence=" apache-2.0 ").validate() is None


def test_manifest_flag_false_refuses_and_true_cannot_widen_the_allowlist():
    with pytest.raises(pl.PlanError, match="eligible"):
        _plan(teacher_distillation_eligible=False).validate()
    _plan(teacher_distillation_eligible=True).validate()
    with pytest.raises(pl.PlanError, match="licence"):
        _plan(teacher_licence="GPL-3.0", teacher_distillation_eligible=True).validate()


@pytest.mark.parametrize(
    "kw",
    [
        dict(teacher_source_kind="hosted_api"),
        dict(teacher_repo="anthropic/claude-opus"),
        dict(teacher_repo="https://api.openai.com/v1"),
        dict(teacher_repo="no-owner"),
        dict(teacher_repo="openai/gpt-4o", teacher_licence="MIT"),
        dict(teacher_repo="somebody/claude-distilled-7b", teacher_licence="MIT"),
    ],
)
def test_hosted_api_teachers_are_refused(kw):
    with pytest.raises(pl.PlanError, match="teacher"):
        _plan(**kw).validate()


def test_the_teacher_source_kind_has_no_permissive_default():
    fields = {f.name: f for f in dataclasses.fields(pl.DistillPlan)}
    assert fields["teacher_source_kind"].default is dataclasses.MISSING


def test_dataset_builder_refuses_hosted_api_teachers_too():
    for kw in (
        dict(teacher_id="openai/gpt-4o"),
        dict(teacher_id="anthropic/claude-opus"),
        dict(teacher_source_kind="hosted_api"),
        dict(teacher_id="https://api.openai.com/v1"),
    ):
        with pytest.raises(ValueError, match="teacher"):
            _builder(**kw)


def test_unpinned_revision_is_refused():
    for rev in ("main", "", "v1.0", "xyz1234"):
        with pytest.raises(pl.PlanError, match="revision"):
            _plan(teacher_revision=rev).validate()


def test_unflagged_dataset_is_refused():
    with pytest.raises(DatasetNotTrainable):
        _plan(data_assets=(("prompts-v1", _asset("a1", training=False)),)).validate()
    with pytest.raises(pl.PlanError, match="dataset"):
        _plan(data_assets=()).validate()


def test_approver_must_differ_from_proposer():
    for approver in ("alice", "", "  "):
        with pytest.raises(pl.PlanError, match="approver"):
            _plan(approver=approver).validate()


@pytest.mark.parametrize("cap", [None, 0, -1.0, float("nan"), float("inf"), True])
def test_budget_cap_must_be_finite_positive(cap):
    with pytest.raises(pl.PlanError, match="budget"):
        _plan(budget_cap=cap).validate()


def test_logit_mode_refuses_tokenizer_mismatch_and_missing():
    other = pl.TokenizerInfo(sha256="c" * 64, vocab_size=151_936)
    with pytest.raises(pl.PlanError, match="tokenizer"):
        _plan(student_tokenizer=other).validate()
    with pytest.raises(pl.PlanError, match="vocab"):
        _plan(student_tokenizer=pl.TokenizerInfo(sha256=TOK.sha256, vocab_size=32_000)).validate()
    with pytest.raises(pl.PlanError, match="tokenizer"):
        _plan(teacher_tokenizer=None).validate()


def test_text_mode_works_across_families_without_matching_tokenizers():
    other = pl.TokenizerInfo(sha256="c" * 64, vocab_size=32_000)
    _plan(mode="text", student_tokenizer=other).validate()
    with pytest.raises(pl.PlanError, match="mode"):
        _plan(mode="kl").validate()


def test_student_tier_must_be_smaller_than_xl():
    with pytest.raises(pl.PlanError, match="tier"):
        _plan(student_tier="XL").validate()


def test_to_approved_job_is_launcher_compatible_and_starts_nothing():
    plan = _plan()
    job = pl.to_approved_job(plan)
    assert [f.name for f in dataclasses.fields(job)] == [f.name for f in dataclasses.fields(ApprovedJob)]
    real = ApprovedJob(**dataclasses.asdict(job))
    assert real.plan_digest == plan.digest() and real.budget_cap == 50.0
    assert real.proposer == "alice" and real.approver == "bob" and real.kind == "distill-logit"
    launcher = GpuLauncher(TierRegistry(), env={})
    launcher.submit(real)
    assert launcher.tick(host=None) == []  # disabled by default: nothing is launched
    assert launcher.skips and "disabled" in launcher.skips[0].reason
    with pytest.raises(pl.PlanError):  # an invalid plan never becomes a job
        pl.to_approved_job(_plan(approver="alice"))


# ---------------------------------------------------------------- dataset.py
HELD = {ds.prompt_hash("held out question one"), ds.prompt_hash("held out question two")}


def _builder(**kw) -> ds.DistillDatasetBuilder:
    base = dict(
        teacher_id="Qwen/Qwen3-32B",
        teacher_revision=SHA,
        teacher_source_kind="open_weights",
        assets={"a1": _asset("a1")},
        held_out_hashes=HELD,
        secret_scanner=scan_output,
    )
    base.update(kw)
    return ds.DistillDatasetBuilder(**base)


def _add(b, prompt="what is gold", out="a metal", **kw):
    args = dict(source_asset_id="a1", generation_params={"temperature": 0.7}, seed=1)
    args.update(kw)
    return b.add(prompt=prompt, teacher_output=out, **args)


def test_record_carries_full_provenance_and_dataset_hash_is_order_independent():
    b = _builder()
    r = _add(b)
    assert (r.source_asset_id, r.teacher_id, r.teacher_revision, r.seed) == ("a1", "Qwen/Qwen3-32B", SHA, 1)
    assert r.generation_params == {"temperature": 0.7} and r.source_asset_sha256 == _asset("a1").sha256
    _add(b, "second", "x")
    b2 = _builder()
    _add(b2, "second", "x")
    _add(b2)
    assert b.sha256() == b2.sha256() and len(b) == 2


def test_duplicates_are_dropped_by_content_hash_and_counted():
    b = _builder()
    assert _add(b) is not None
    assert _add(b) is None
    assert _add(b, seed=9, generation_params={"temperature": 1.0}) is None  # same content, other params
    assert len(b) == 1 and b.duplicates == 2


def test_contaminated_prompt_is_refused_even_with_whitespace_and_case_changes():
    b = _builder()
    for p in ("held out question one", "  Held   OUT question one\n"):
        with pytest.raises(ds.ContaminatedPrompt):
            _add(b, p)
    assert len(b) == 0 and b.refusals[0][0] == "contaminated"


def test_raw_sha256_of_the_prompt_in_the_held_out_set_also_blocks():
    raw = hashlib.sha256(b"verbatim eval prompt").hexdigest()
    b = _builder(held_out_hashes={raw})
    with pytest.raises(ds.ContaminatedPrompt):
        _add(b, "verbatim eval prompt")


def test_empty_held_out_set_is_refused_fail_closed():
    with pytest.raises(ValueError, match="held-out"):
        _builder(held_out_hashes=set())


def test_secrets_in_prompt_output_or_params_are_refused():
    key = "AKIA" + "ABCDEFGHIJKLMNOP"
    b = _builder()
    with pytest.raises(ds.SecretInRecord):
        _add(b, f"my key is {key}")
    with pytest.raises(ds.SecretInRecord):
        _add(b, out=f"use {key}")
    with pytest.raises(ds.SecretInRecord):
        _add(b, generation_params={"note": key})
    assert len(b) == 0


def test_untrainable_or_unknown_source_asset_is_refused():
    b = _builder(assets={"a1": _asset("a1", training=False)})
    with pytest.raises(ds.AssetNotTrainable):
        _add(b)
    with pytest.raises(ds.AssetNotTrainable):
        _add(_builder(), source_asset_id="nope")


def test_bad_inputs_are_refused():
    b = _builder()
    with pytest.raises(ValueError):
        _add(b, "   ")
    with pytest.raises(ValueError):
        _add(b, seed=-1)
    with pytest.raises(ValueError):
        _add(b, seed=True)
    with pytest.raises(ValueError):
        _builder(teacher_revision="main")
    with pytest.raises(TypeError):
        _builder(secret_scanner=None)


# ---------------------------------------------------------------- losses.py
def _rand(seed=0, n=5, k=4):
    r = np.random.default_rng(seed)
    return r.normal(size=(n, k)), r.normal(size=(n, k)), r.integers(0, k, size=n)


def test_kl_loss_is_zero_when_student_equals_teacher_and_positive_otherwise():
    zs, zt, _ = _rand()
    assert losses.kl_distillation_loss(zt, zt, 2.0) == pytest.approx(0.0, abs=1e-12)
    assert losses.kl_distillation_loss(zs, zt, 2.0) > 0


def test_kl_loss_has_the_t_squared_scaling():
    zs, zt, _ = _rand()
    T = 3.0
    p = losses.softmax(zt, T)
    q = losses.softmax(zs, T)
    manual = float(np.mean(np.sum(p * (np.log(p) - np.log(q)), axis=1)))
    assert losses.kl_distillation_loss(zs, zt, T) == pytest.approx(T**2 * manual, rel=1e-10)


@pytest.mark.parametrize("alpha", [1.0, 0.6, 0.0])
@pytest.mark.parametrize("T", [1.0, 2.5])
def test_logit_gradient_matches_finite_differences(alpha, T):
    zs, zt, y = _rand(3)
    g = losses.distillation_grad(zs, zt, y, temperature=T, alpha=alpha)
    num = np.zeros_like(zs)
    eps = 1e-6
    for i in range(zs.shape[0]):
        for j in range(zs.shape[1]):
            a, b = zs.copy(), zs.copy()
            a[i, j] += eps
            b[i, j] -= eps
            fa = losses.distillation_loss(a, zt, y, temperature=T, alpha=alpha)
            fb = losses.distillation_loss(b, zt, y, temperature=T, alpha=alpha)
            num[i, j] = (fa - fb) / (2 * eps)
    assert np.max(np.abs(num - g)) < 1e-7


def test_loss_validation():
    zs, zt, y = _rand()
    for bad in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            losses.kl_distillation_loss(zs, zt, bad)
    with pytest.raises(ValueError):
        losses.distillation_loss(zs, zt, y, temperature=2.0, alpha=1.5)
    with pytest.raises(ValueError):
        losses.distillation_loss(zs, zt, None, temperature=2.0, alpha=0.5)  # hard term needs labels
    with pytest.raises(ValueError):
        losses.kl_distillation_loss(zs, zt[:, :3], 2.0)
    with pytest.raises(ValueError):
        losses.distillation_loss(zs, zt, y[:2], temperature=2.0, alpha=0.5)
    with pytest.raises(ValueError):
        losses.kl_distillation_loss(np.full_like(zs, np.nan), zt, 2.0)
    assert math.isfinite(losses.distillation_loss(zs, zt, None, temperature=2.0, alpha=1.0))


# ---------------------------------------------------------------- toy_train.py
def test_mlp_parameter_gradients_match_finite_differences():
    r = np.random.default_rng(1)
    X = r.normal(size=(7, 5))
    zt = r.normal(size=(7, 3))
    y = r.integers(0, 3, size=7)
    params = toy_train.init_params(5, 4, 3, seed=2)
    _, grads = toy_train.loss_and_grads(params, X, zt, y, temperature=2.0, alpha=0.5)
    eps = 1e-6
    for name, arr in params.items():
        flat = arr.ravel()
        for idx in range(0, flat.size, max(1, flat.size // 6)):
            saved = flat[idx]
            flat[idx] = saved + eps
            hi, _ = toy_train.loss_and_grads(params, X, zt, y, temperature=2.0, alpha=0.5)
            flat[idx] = saved - eps
            lo, _ = toy_train.loss_and_grads(params, X, zt, y, temperature=2.0, alpha=0.5)
            flat[idx] = saved
            assert (hi - lo) / (2 * eps) == pytest.approx(grads[name].ravel()[idx], abs=1e-7), name


MARGIN = 0.04  # mean held-out agreement gain, measured 0.087 over these seeds when written


def test_distilled_student_beats_hard_label_student_on_held_out_synthetic_data():
    gains = []
    for seed in range(6):
        c = toy_train.compare(seed)
        gains.append(c.distilled_accuracy - c.hard_accuracy)
        assert c.data == "synthetic" and c.n_heldout >= 2000
    assert np.mean(gains) >= MARGIN, gains
    assert min(gains) > 0.02, gains  # every seed, not just on average


def test_soft_targets_beat_hard_labels_on_the_SAME_rows_not_just_more_rows():
    """The matched arm removes the confound: both students see the same 660 teacher-labelled rows."""
    gains = []
    for seed in range(6):
        c = toy_train.compare(seed)
        gains.append(c.distilled_accuracy - c.hard_matched_accuracy)
        assert c.hard_matched_accuracy > c.hard_accuracy  # most of the big gap is just "more labelled rows"
    assert np.mean(gains) >= 0.01, gains
    assert min(gains) > 0.0, gains


def test_toy_comparison_is_deterministic_for_a_seed():
    assert toy_train.compare(3) == toy_train.compare(3)


def test_recorded_run_lands_in_the_experiment_ledger_with_dataset_hash(tmp_path):
    store = ExperimentStore(tmp_path / "exp.jsonl")
    run = toy_train.run_recorded(store, author="alice", git_commit="abcdef1", seeds=(0, 1))
    got = store.get(run.run_id)
    assert got.finished and got.entrypoint.startswith("ml.distill.toy_train")
    assert got.metrics["mean_gain"] > 0 and got.datasets and len(got.datasets[0].sha256) == 64
    assert got.hyperparameters["data"] == "synthetic"
    assert got.approvals == ()  # a run is never self-approved


def test_nothing_registers_or_promotes_a_model(tmp_path, monkeypatch):
    from ml.loop import promotion
    import ml.model_registry as mr

    def boom(*a, **k):
        raise AssertionError("distillation must never register or promote a model")

    monkeypatch.setattr(mr.ModelRegistry, "promote", boom)
    monkeypatch.setattr(promotion.PromotionDesk, "promote", boom)
    store = ExperimentStore(tmp_path / "e.jsonl")
    toy_train.run_recorded(store, author="alice", git_commit="abcdef1", seeds=(0,))
    with pytest.raises(TrainerUnavailable):
        lora_plan.run_lora(_lora())
    src = "\n".join(p.read_text() for p in (ROOT / "ml" / "distill").glob("*.py"))
    for needle in ("ModelRegistry", "PromotionDesk", "registry_promoter", "TierRegistry", ".promote(", ".transition("):
        assert needle not in src, needle


# ---------------------------------------------------------------- lora_plan.py
def _lora(**kw) -> lora_plan.LoraPlan:
    base = dict(
        base_model_id="Qwen/Qwen3-4B",
        rank=16,
        alpha=32.0,
        target_modules=("q_proj", "v_proj"),
        datasets=(("ds-1", _asset("a1")),),
        author="alice",
        git_commit="abcdef1",
    )
    base.update(kw)
    return lora_plan.LoraPlan(**base)


def test_lora_plan_validates_and_run_always_refuses():
    p = _lora()
    p.validate()
    assert p.kind == "lora"
    assert _lora(load_in_4bit=True).kind == "qlora"
    with pytest.raises(TrainerUnavailable, match="Nothing was trained"):
        lora_plan.run_lora(p)


@pytest.mark.parametrize(
    "kw",
    [
        dict(rank=0),
        dict(rank=True),
        dict(rank=4096),
        dict(alpha=0.0),
        dict(alpha=float("nan")),
        dict(target_modules=()),
        dict(target_modules=("q_proj", "q_proj")),
        dict(target_modules=("q proj; rm -rf",)),
        dict(dropout=1.0),
        dict(load_in_4bit=True, quant_type="int3"),
        dict(base_model_id=""),
        dict(datasets=()),
        dict(author=""),
    ],
)
def test_lora_plan_refuses_bad_config(kw):
    with pytest.raises(lora_plan.LoraPlanError):
        _lora(**kw).validate()


def test_lora_plan_refuses_untrainable_data_and_an_invalid_plan_never_reaches_the_refusal():
    with pytest.raises(DatasetNotTrainable):
        _lora(datasets=(("d", _asset("a1", training=False)),)).validate()
    with pytest.raises(lora_plan.LoraPlanError):
        lora_plan.run_lora(_lora(rank=0))


# ---------------------------------------------------------------- boundaries
def test_distill_modules_do_not_import_trading_network_ai_or_training_stacks():
    banned = {
        "risk", "execution", "brokers", "backtesting", "strategies", "core", "requests", "httpx", "socket",
        "ai", "torch", "transformers", "peft", "trl", "bitsandbytes", "huggingface_hub", "subprocess",
    }  # fmt: skip
    files = list((ROOT / "ml" / "distill").glob("*.py"))
    assert len(files) >= 6
    for f in files:
        for node in ast.walk(ast.parse(f.read_text())):
            mods: list[str] = []
            if isinstance(node, ast.ImportFrom):
                mods = [node.module or ""]
            elif isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            for m in mods:
                assert m.split(".")[0] not in banned and not m.startswith("urllib"), f"{f}: {m}"

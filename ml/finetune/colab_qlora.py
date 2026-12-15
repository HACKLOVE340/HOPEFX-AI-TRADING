# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""LoRA / QLoRA fine-tuning of the HOPEFX assistant on one A100 40 GB (owner approval 2026-12-14).

What this module decides, without torch (so it is testable here):

* ``SIZE_PLANS``: the model, precision, LoRA settings, batch shape, token budget and the
  VRAM the run needs, per size. The VRAM and time figures are ESTIMATES from model size
  and sequence length, not measurements; the run records the measured peak and speed.
* ``check_fits``: refuses a size whose estimate does not fit the GPU that is present.
* ``check_approved``: refuses a model that ``ml/model_manifest/owner_approvals.json`` does
  not list at the manifest's pinned revision (XL is not listed, so it is refused).
* ``check_licence_file``: refuses a downloaded model whose LICENSE bytes differ from the
  approved sha256.

What needs torch, transformers, peft and bitsandbytes (only on the Colab runtime):
``make_trainer`` returns a trainer for ``ml.finetune.pipeline.run_finetune``. It trains on
the assistant turn only (the question and system prompt are masked), measures the held-out
loss of the BASE model and of the fine-tuned adapter on the same eval examples, and saves
the adapter. It registers, promotes and activates nothing, and nothing it produces is
read by signals, orders or risk.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
APPROVALS = REPO_ROOT / "ml" / "model_manifest" / "owner_approvals.json"
MANIFEST = REPO_ROOT / "ml" / "model_manifest" / "manifest.json"
DENSE_TARGETS = ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj")
ATTENTION_TARGETS = ("q_proj", "k_proj", "v_proj", "o_proj")


class SizeDoesNotFit(RuntimeError):
    """The chosen size needs more GPU memory than the runtime has."""


class ModelNotApproved(PermissionError):
    """The model is not in the owner's approval record at the pinned revision."""


class LicenceMismatch(PermissionError):
    """The downloaded LICENSE file is not the one that was approved."""


@dataclass(frozen=True)
class SizePlan:
    size: str
    model_id: str
    quant_4bit: bool
    lora_r: int
    lora_alpha: int
    target_modules: tuple[str, ...]
    max_seq_len: int
    micro_batch: int
    grad_accum: int
    learning_rate: float
    max_train_tokens: int  # stop after this many supervised+context tokens (one pass at most)
    est_vram_gb: float  # ESTIMATE of peak use
    min_gpu_gb: float  # refuse below this total GPU memory
    est_tokens_per_s: float  # ESTIMATE of A100 throughput, used only for the time estimate
    note: str


#: XL (Qwen3-235B-A22B, ~470 GB of weights) has no plan: it cannot be trained on one A100 (40 or 80 GB).
#: 40 GB profile (A100 40 GB). Every number below is an ESTIMATE, not a measurement.
SIZE_PLANS: dict[str, SizePlan] = {
    "S": SizePlan("S", "Qwen/Qwen3-4B", False, 32, 64, DENSE_TARGETS, 2048, 4, 4, 2e-4, 40_000_000,
                  16.0, 20.0, 4000.0, "bf16 LoRA; ~8 GB of weights"),
    "M": SizePlan("M", "Qwen/Qwen3-8B", False, 32, 64, DENSE_TARGETS, 2048, 2, 8, 2e-4, 30_000_000,
                  25.0, 30.0, 2200.0, "bf16 LoRA; ~16 GB of weights"),
    "L": SizePlan("L", "Qwen/Qwen3-32B", True, 16, 32, DENSE_TARGETS, 2048, 1, 16, 1e-4, 6_000_000,
                  29.0, 36.0, 500.0, "4-bit NF4 QLoRA; ~19 GB of quantised weights"),
    "L-MoE": SizePlan("L-MoE", "Qwen/Qwen3-30B-A3B", True, 16, 32, ATTENTION_TARGETS, 2048, 1, 16, 1e-4,
                      8_000_000, 24.0, 32.0, 700.0,
                      "4-bit QLoRA on attention only; mixture-of-experts layers train slowly under bitsandbytes"),
}  # fmt: skip

#: 80 GB profile (A100 80 GB): same models, ranks and learning rates; longer sequences, bigger
#: micro-batches and larger token budgets. The effective batch (micro_batch x grad_accum) is kept at 16.
#: L stays 4-bit: Qwen3-32B in bf16 is ~65 GB of weights alone and does not leave room to train on 80 GB.
SIZE_PLANS_80GB: dict[str, SizePlan] = {
    "S": SizePlan("S", "Qwen/Qwen3-4B", False, 32, 64, DENSE_TARGETS, 4096, 8, 2, 2e-4, 60_000_000,
                  35.0, 70.0, 4500.0, "bf16 LoRA, 4096-token sequences (80 GB profile)"),
    "M": SizePlan("M", "Qwen/Qwen3-8B", False, 32, 64, DENSE_TARGETS, 4096, 4, 4, 2e-4, 45_000_000,
                  50.0, 70.0, 2500.0, "bf16 LoRA, 4096-token sequences (80 GB profile)"),
    "L": SizePlan("L", "Qwen/Qwen3-32B", True, 16, 32, DENSE_TARGETS, 4096, 2, 8, 1e-4, 15_000_000,
                  45.0, 70.0, 600.0, "4-bit NF4 QLoRA, 4096-token sequences (80 GB profile)"),
    "L-MoE": SizePlan("L-MoE", "Qwen/Qwen3-30B-A3B", True, 16, 32, ATTENTION_TARGETS, 4096, 2, 8, 1e-4,
                      15_000_000, 40.0, 70.0, 900.0,
                      "4-bit QLoRA on attention only, 4096-token sequences (80 GB profile)"),
}  # fmt: skip

#: 24 GB profile (an L4, which Colab often gives when no A100 is free). Only S has a plan: Qwen3-4B as
#: 4-bit QLoRA, 1024-token sequences, micro-batch 1 with 16 accumulation steps (effective batch 16, as in
#: the other profiles), gradient checkpointing, bf16 compute (the L4 supports bf16). M, L and L-MoE get
#: their 40 GB plans on a GPU this small, and check_fits refuses them. All numbers are ESTIMATES.
SIZE_PLANS_24GB: dict[str, SizePlan] = {
    "S": SizePlan("S", "Qwen/Qwen3-4B", True, 32, 64, DENSE_TARGETS, 1024, 1, 16, 2e-4, 10_000_000,
                  10.0, 20.0, 900.0, "4-bit NF4 QLoRA, 1024-token sequences (24 GB profile, e.g. L4)"),
}  # fmt: skip

#: A GPU with at least this much total memory gets the 80 GB profile (an "80 GB" A100 reports ~79 GB).
PROFILE_80GB_MIN_GB = 70.0
#: Below this total GPU memory the 24 GB profile applies (an L4 reports ~22 GB, an A100 40 GB ~39.4 GB).
PROFILE_24GB_MAX_GB = 30.0


def plan_for(size: str, gpu_total_gb: float | None = None) -> SizePlan:
    """The plan for ``size``, chosen by the detected GPU memory.

    80 GB profile at >= 70 GB; the 24 GB profile below 30 GB for the sizes it has (S only);
    otherwise the 40 GB profile (which check_fits then refuses if the GPU is too small).
    """
    if size not in SIZE_PLANS:
        raise SizeDoesNotFit(
            f"no plan for size {size!r}; choose one of {sorted(SIZE_PLANS)} "
            "(XL, 235B, cannot train on one A100, 40 or 80 GB)"
        )
    if gpu_total_gb is not None and gpu_total_gb >= PROFILE_80GB_MIN_GB:
        return SIZE_PLANS_80GB[size]
    if gpu_total_gb is not None and gpu_total_gb < PROFILE_24GB_MAX_GB and size in SIZE_PLANS_24GB:
        return SIZE_PLANS_24GB[size]
    return SIZE_PLANS[size]


def check_fits(plan: SizePlan, gpu_total_gb: float | None) -> None:
    if gpu_total_gb is None:
        raise SizeDoesNotFit("no CUDA GPU is visible; choose a GPU runtime (A100) in Colab")
    if gpu_total_gb < plan.min_gpu_gb:
        hint = (
            "; on a GPU of this size (such as an L4) only size S fits"
            if gpu_total_gb < PROFILE_24GB_MAX_GB and gpu_total_gb >= SIZE_PLANS_24GB["S"].min_gpu_gb
            else ""
        )
        raise SizeDoesNotFit(
            f"size {plan.size} ({plan.model_id}) needs a GPU with at least {plan.min_gpu_gb:g} GB "
            f"(estimated peak {plan.est_vram_gb:g} GB); this GPU has {gpu_total_gb:.1f} GB{hint}"
        )


def estimate_hours(plan: SizePlan, train_tokens: int) -> float:
    """ESTIMATE: tokens actually trained (capped by the plan's budget) / estimated throughput."""
    return min(train_tokens, plan.max_train_tokens) / plan.est_tokens_per_s / 3600.0


def check_approved(model_id: str, approvals: Path = APPROVALS, manifest: Path = MANIFEST) -> dict[str, Any]:
    appr = json.loads(approvals.read_text(encoding="utf-8"))
    entry = next((m for m in appr.get("models", []) if m.get("id") == model_id), None)
    if entry is None:
        raise ModelNotApproved(f"{model_id} is not in {approvals.name}; the owner has not approved downloading it")
    rec = next((m for m in json.loads(manifest.read_text(encoding="utf-8"))["models"] if m["id"] == model_id), None)
    if rec is None:
        raise ModelNotApproved(f"{model_id} is not in manifest.json")
    if rec["revision"] != entry["revision"]:
        raise ModelNotApproved(
            f"{model_id}: manifest revision {rec['revision']} is not the approved {entry['revision']}"
        )
    if rec.get("licence_file_sha256") != entry["licence_file_sha256"]:
        raise ModelNotApproved(f"{model_id}: manifest LICENSE hash is not the approved one")
    return {"approval_id": appr["approval_id"], **entry}


def check_licence_file(model_dir: Path, expected_sha256: str) -> None:
    lic = model_dir / "LICENSE"
    if not lic.is_file():
        raise LicenceMismatch(f"{lic} is missing; refusing to train without the approved licence file")
    got = hashlib.sha256(lic.read_bytes()).hexdigest()
    if got != expected_sha256:
        raise LicenceMismatch(f"{lic} sha256 {got} is not the approved {expected_sha256}")


# --------------------------------------------------------------------------- the trainer (Colab only)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def encode_examples(tokenizer: Any, records: Sequence[Mapping[str, Any]], max_len: int) -> tuple[list[dict], dict]:
    """Token ids with labels on the assistant turn only. Returns (encoded, counts)."""
    out, counts = [], {"template_mismatch": 0, "no_answer_left_after_truncation": 0}
    for rec in records:
        msgs = rec["messages"]
        full = tokenizer.apply_chat_template(msgs, tokenize=False, enable_thinking=False)
        prompt = tokenizer.apply_chat_template(
            msgs[:-1], tokenize=False, add_generation_prompt=True, enable_thinking=False
        )
        if not full.startswith(prompt):
            counts["template_mismatch"] += 1
            continue
        p_ids = tokenizer(prompt, add_special_tokens=False)["input_ids"]
        f_ids = tokenizer(full, add_special_tokens=False)["input_ids"][:max_len]
        labels = [-100] * min(len(p_ids), len(f_ids)) + f_ids[len(p_ids) :]
        if all(x == -100 for x in labels):
            counts["no_answer_left_after_truncation"] += 1
            continue
        out.append({"input_ids": f_ids, "labels": labels})
    return out, counts


def make_trainer(plan: SizePlan, model_dir: Path, eval_path: Path, *, eval_cap: int = 800, seed: int = 0):
    """A ``run_finetune`` trainer: (config) -> (metrics, artifact paths). Imports torch lazily."""

    def trainer(config: Any) -> tuple[dict[str, float], list[str]]:  # pragma: no cover - needs a CUDA GPU
        import torch
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        torch.manual_seed(seed)
        random.seed(seed)
        out = Path(config.output_dir)
        log = (out / "train_log.jsonl").open("a", encoding="utf-8")
        tok = AutoTokenizer.from_pretrained(str(model_dir))
        if tok.pad_token is None:
            tok.pad_token = tok.eos_token
        kwargs: dict[str, Any] = {"torch_dtype": torch.bfloat16, "attn_implementation": "sdpa"}
        if plan.quant_4bit:
            kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=torch.bfloat16,
            )
            kwargs["device_map"] = {"": 0}
        model = AutoModelForCausalLM.from_pretrained(str(model_dir), **kwargs)
        if not plan.quant_4bit:
            model.to("cuda")
        model.config.use_cache = False
        if plan.quant_4bit:
            model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
        else:
            model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
            model.enable_input_require_grads()
        model = get_peft_model(
            model,
            LoraConfig(r=plan.lora_r, lora_alpha=plan.lora_alpha, lora_dropout=0.05,
                       target_modules=list(plan.target_modules), task_type="CAUSAL_LM"),
        )  # fmt: skip

        train_recs = _read_jsonl(out / "train.jsonl")
        eval_recs = _read_jsonl(eval_path)
        random.Random(seed).shuffle(train_recs)
        random.Random(seed + 1).shuffle(eval_recs)
        train, tcounts = encode_examples(tok, train_recs, plan.max_seq_len)
        evals, ecounts = encode_examples(tok, eval_recs[:eval_cap], plan.max_seq_len)
        budget, used, kept = plan.max_train_tokens, 0, []
        for ex in train:
            if used + len(ex["input_ids"]) > budget:
                break
            kept.append(ex)
            used += len(ex["input_ids"])
        if not kept:
            raise RuntimeError("no training example survived encoding; nothing was trained")
        train = sorted(kept, key=lambda e: len(e["input_ids"]))  # length-grouped batches waste less padding
        batches = [train[i : i + plan.micro_batch] for i in range(0, len(train), plan.micro_batch)]
        random.Random(seed + 2).shuffle(batches)

        def collate(rows: list[dict]) -> dict[str, Any]:
            n = max(len(r["input_ids"]) for r in rows)
            ids = torch.full((len(rows), n), tok.pad_token_id, dtype=torch.long)
            lab = torch.full((len(rows), n), -100, dtype=torch.long)
            att = torch.zeros((len(rows), n), dtype=torch.long)
            for i, r in enumerate(rows):
                L = len(r["input_ids"])
                ids[i, :L] = torch.tensor(r["input_ids"])
                lab[i, :L] = torch.tensor(r["labels"])
                att[i, :L] = 1
            return {"input_ids": ids.cuda(), "labels": lab.cuda(), "attention_mask": att.cuda()}

        @torch.no_grad()
        def eval_loss() -> float:
            model.eval()
            total, n_tok = 0.0, 0
            for i in range(0, len(evals), plan.micro_batch):
                b = collate(evals[i : i + plan.micro_batch])
                logits = model(input_ids=b["input_ids"], attention_mask=b["attention_mask"]).logits[:, :-1]
                tgt = b["labels"][:, 1:]
                loss = torch.nn.functional.cross_entropy(
                    logits.float().reshape(-1, logits.size(-1)), tgt.reshape(-1), ignore_index=-100, reduction="sum"
                )
                total += float(loss)
                n_tok += int((tgt != -100).sum())
            model.train()
            return total / max(n_tok, 1)

        with model.disable_adapter():
            base_loss = eval_loss()
        log.write(json.dumps({"event": "base_eval", "loss": base_loss}) + "\n")
        log.flush()

        params = [p for p in model.parameters() if p.requires_grad]
        if plan.quant_4bit:
            import bitsandbytes as bnb

            opt = bnb.optim.PagedAdamW8bit(params, lr=plan.learning_rate, weight_decay=0.0)
        else:
            opt = torch.optim.AdamW(params, lr=plan.learning_rate, weight_decay=0.0, fused=True)
        epochs = max(1, int(getattr(getattr(config, "lora", None), "epochs", 1) or 1))
        steps = max(1, math.ceil(len(batches) / plan.grad_accum)) * epochs
        warm = max(1, steps // 30)
        sched = torch.optim.lr_scheduler.LambdaLR(
            opt,
            lambda s: (s + 1) / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, steps - warm))),
        )
        torch.cuda.reset_peak_memory_stats()
        model.train()
        t0, seen, step, last = time.time(), 0, 0, float("nan")
        schedule = [(e, i, b_rows) for e in range(epochs) for i, b_rows in enumerate(batches)]
        for e, i, b_rows in schedule:
            b = collate(b_rows)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                loss = model(**b).loss / plan.grad_accum
            loss.backward()
            seen += int(b["attention_mask"].count_nonzero())  # 0/1 mask: count of real tokens
            if (i + 1) % plan.grad_accum == 0 or i + 1 == len(batches):
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                opt.step()
                sched.step()
                opt.zero_grad(set_to_none=True)
                step += 1
                last = float(loss) * plan.grad_accum
                if step % 10 == 0 or step == steps:
                    el = time.time() - t0
                    log.write(json.dumps({"event": "train", "step": step, "of": steps, "loss": last,
                                          "tokens": seen, "tokens_per_s": seen / el, "elapsed_s": el}) + "\n")  # fmt: skip
                    log.flush()
                if step % 200 == 0:
                    model.save_pretrained(str(out / "adapter_checkpoint"))
            if i + 1 == len(batches):
                # End of an epoch: a named adapter checkpoint on Drive, kept (not overwritten), so a
                # runtime that disconnects later still leaves every finished epoch behind.
                epoch_dir = out / f"adapter_epoch{e + 1}"
                model.save_pretrained(str(epoch_dir))
                tok.save_pretrained(str(epoch_dir))
                log.write(json.dumps({"event": "epoch_checkpoint", "epoch": e + 1, "of": epochs, "step": step,
                                      "path": str(epoch_dir)}) + "\n")  # fmt: skip
                log.flush()
        train_s = time.time() - t0
        adapter_loss = eval_loss()
        adapter_dir = out / "adapter"
        model.save_pretrained(str(adapter_dir))
        tok.save_pretrained(str(adapter_dir))
        metrics = {
            "base_eval_loss": base_loss,
            "adapter_eval_loss": adapter_loss,
            "base_eval_perplexity": math.exp(min(base_loss, 50.0)),
            "adapter_eval_perplexity": math.exp(min(adapter_loss, 50.0)),
            "eval_loss_change": adapter_loss - base_loss,
            "eval_examples": float(len(evals)),
            "train_examples": float(len(train)),
            "train_tokens": float(seen),
            "train_steps": float(step),
            "epochs": float(epochs),
            "train_seconds": train_s,
            "tokens_per_second": seen / max(train_s, 1e-9),
            "final_train_loss": last,
            "peak_vram_gb": torch.cuda.max_memory_allocated() / 1024**3,
            "skipped_template_mismatch": float(tcounts["template_mismatch"] + ecounts["template_mismatch"]),
        }
        log.write(json.dumps({"event": "done", **metrics}) + "\n")
        log.close()
        return metrics, sorted(str(p) for p in adapter_dir.rglob("*") if p.is_file())

    return trainer

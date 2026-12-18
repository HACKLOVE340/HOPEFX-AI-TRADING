#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Fine-tune the HOPEFX assistant (Qwen3 S / M / L) with LoRA or QLoRA on a Colab A100 40 GB.

Owner approval: ``ml/model_manifest/owner_approvals.json`` (Hop, 2026-12-14). The assistant
explains the platform, its code and past trades; it is not wired into signals, orders or
risk, and this script registers, promotes and activates nothing.

Order, each step refusing before the next one runs:

1. the size has a plan (XL has none) and the model is in the approval record at the
   manifest's pinned revision;
2. a CUDA GPU is present and big enough for the size's estimate (``--plan-only`` stops here
   and prints the plan and the time estimate without a GPU);
3. the Hugging Face instruction datasets are pinned (``scripts/pin_hf_sft_datasets.py``,
   licence rules) and fetched with every file hash verified (``--no-hf`` skips them);
4. the model is fetched at its pinned revision with every file hash verified, and its
   LICENSE bytes must equal the approved sha256;
5. the training data is built (``scripts/build_assistant_sft_data.py``: secrets, personal
   data and the sealed window filtered, eval held out);
6. the training file is registered as an ``ai.knowledge`` asset whose source the owner's
   approval cleared for training, so ``ml.finetune.pipeline.run_finetune`` (the repo's
   governed path) accepts it, records the run in ``ml/experiment_tracker.py`` and trains;
7. ``summary.json`` and ``summary.md`` report the measured base and fine-tuned held-out loss.

``--boundary-clean`` (owner rule 63.7, the private Hugging Face route) trains only on data
built with ``build_assistant_sft_data.py --boundary-clean``: no trade records and no HF rows
(it implies ``--no-hf``), every example audited. The built data is re-verified
(``verify_boundary_manifest``) before training; a model trained any other way is refused by
``scripts/publish_assistant_hf.py``.

Everything is written under ``--out`` (Google Drive in the notebook), which must be
outside the repository. Exit 0 trained, 1 failed, 2 refused.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ml.finetune.colab_qlora import (
    LicenceMismatch,
    ModelNotApproved,
    SizeDoesNotFit,
    check_approved,
    check_fits,
    check_licence_file,
    estimate_hours,
    SIZE_PLANS_24GB,
    SIZE_PLANS_80GB,
    plan_for,
)

MIN_FREE_BYTES = 4 * 1024**3  # directive 63.8


def _gpu_total_gb() -> tuple[float | None, str]:
    try:
        import torch
    except ImportError:
        return None, "torch not installed"
    if not torch.cuda.is_available():
        return None, "no CUDA device"
    props = torch.cuda.get_device_properties(0)
    return props.total_memory / 1024**3, props.name


def _run(cmd: list[str]) -> int:
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=REPO_ROOT, check=False).returncode


def _fetch(manifest: Path, dest: Path, selector: list[str], approval_id: str) -> int:
    return _run(
        [sys.executable, "scripts/fetch_model_manifest.py", "--manifest", str(manifest), "--dest", str(dest),
         *selector, "--execute", "--i-have-read-the-licence", "--approved-run", approval_id,
         "--margin-bytes", str(MIN_FREE_BYTES)]
    )  # fmt: skip


def _register_training_asset(train_file: Path, approval: dict[str, Any], hf_pinned: Path | None) -> Any:
    """The training file as a governed asset, cleared by the owner's recorded approval."""
    from ai.knowledge import Asset, AssetState, KnowledgeRegistry, Source, SourceType, TrustStatus

    reg = KnowledgeRegistry()
    licences = "AGPL-3.0 (HOPEFX's own repository)"
    if hf_pinned is not None:
        pinned = json.loads(hf_pinned.read_text(encoding="utf-8"))
        licences += "; " + ", ".join(f"{d['id']} ({d['licence']})" for d in pinned["datasets"])
    src = reg.add_source(
        Source(
            id="hopefx-assistant-sft",
            provider="HOPEFX repository + pinned Hugging Face datasets",
            canonical_url="https://github.com/HACKLOVE340/HOPEFX-AI-TRADING",
            source_type=SourceType.REPOSITORY,
            owner="Hop (owner)",
            licence=licences,
            trust_status=TrustStatus.PROVISIONAL,
        )
    )
    reason = f"owner approval {approval['approval_id']} (Hop, 2026-12-14): assistant LoRA on Colab"
    reg.update_source_flags(
        src.id, actor="owner:Hop", reason=reason, retrieval_allowed=True, training_allowed=True,
        licence_review_status="approved",
    )  # fmt: skip
    asset = reg.add_asset(
        Asset(
            id=f"hopefx-assistant-sft:{hashlib.sha256(train_file.read_bytes()).hexdigest()[:16]}",
            source=reg.get_source(src.id),
            sha256=hashlib.sha256(train_file.read_bytes()).hexdigest(),
            event_time=None,
            published_time=None,
            ingested_time=dt.datetime.now(dt.UTC),
        )
    )
    for state in (AssetState.REVIEWED, AssetState.QUARANTINED, AssetState.VALIDATED, AssetState.APPROVED):
        asset.transition(state, reason=reason, actor="owner:Hop")
    return asset


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--size", required=True, help="S, M, L or L-MoE (XL is refused)")
    ap.add_argument("--out", type=Path, required=True, help="output folder outside the repository (Drive)")
    ap.add_argument("--model-root", type=Path, required=True, help="where weights and datasets are fetched")
    ap.add_argument("--author", default="Hop (Colab)")
    ap.add_argument("--no-hf", action="store_true", help="train on repository data only")
    ap.add_argument("--epochs", type=int, default=1, help="passes over the training data; each saves adapter_epochN")
    ap.add_argument("--plan-only", action="store_true", help="print the plan and estimates; download and train nothing")
    ap.add_argument(
        "--boundary-clean", action="store_true",
        help="rule 63.7: train without trade records or HF rows, so the model may go to a private HF repo",
    )  # fmt: skip
    args = ap.parse_args(argv)
    if args.boundary_clean:
        args.no_hf = True  # HF rows are outside a boundary-clean build (two candidate sets are finance data)

    out = args.out.resolve()
    if out == REPO_ROOT or REPO_ROOT in out.parents:
        print("REFUSED: --out must be outside the repository", file=sys.stderr)
        return 2
    gpu_gb, gpu_name = _gpu_total_gb()
    try:
        plan = plan_for(args.size, gpu_gb)
        approval = check_approved(plan.model_id)
    except (SizeDoesNotFit, ModelNotApproved) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    print(f"gpu: {gpu_name} {gpu_gb if gpu_gb is None else round(gpu_gb, 1)} GB")
    print(f"plan: {plan}")
    if args.plan_only:
        # With no GPU visible, show both profiles so the choice can be seen before a runtime is attached.
        if gpu_gb is not None:
            shown = [plan]
        else:
            shown = [plan_for(args.size, None), plan_for(args.size, 80.0)]
            if args.size in SIZE_PLANS_24GB:
                shown.insert(0, SIZE_PLANS_24GB[args.size])
        for p in shown:
            if p is SIZE_PLANS_80GB.get(p.size):
                label = "80 GB profile"
            elif p is SIZE_PLANS_24GB.get(p.size):
                label = "24 GB profile"
            else:
                label = "40 GB profile"
            for toks in (5_000_000, 15_000_000, 30_000_000):
                print(
                    f"estimate ({label}): {toks:,} training tokens -> {estimate_hours(p, toks):.1f} h "
                    f"(budget cap {p.max_train_tokens:,}; est. peak {p.est_vram_gb:g} GB)"
                )
        return 0
    try:
        check_fits(plan, gpu_gb)
    except SizeDoesNotFit as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2

    run_dir = out / f"assistant-{plan.size}-{dt.datetime.now(dt.UTC).strftime('%Y%m%dT%H%M%SZ')}"
    data_dir = run_dir / "data"
    run_dir.mkdir(parents=True, exist_ok=False)
    args.model_root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(args.model_root).free < MIN_FREE_BYTES:
        print("REFUSED: less than 4 GB free where weights would go (directive 63.8)", file=sys.stderr)
        return 2

    hf_pinned: Path | None = None
    if not args.no_hf:
        hf_pinned = run_dir / "hf_sft_pinned.json"
        rc = _run([sys.executable, "scripts/pin_hf_sft_datasets.py", "--out", str(hf_pinned)])
        if rc != 0:
            print("REFUSED: no Hugging Face dataset passed the licence rules; rerun with --no-hf", file=sys.stderr)
            return 2
        for ds in json.loads(hf_pinned.read_text(encoding="utf-8"))["datasets"]:
            if _fetch(hf_pinned, args.model_root, ["--dataset", ds["id"]], approval["approval_id"]) != 0:
                print(f"FAILED: dataset {ds['id']} did not download and verify", file=sys.stderr)
                return 1

    manifest = REPO_ROOT / "ml" / "model_manifest" / "manifest.json"
    if _fetch(manifest, args.model_root, ["--model", plan.model_id], approval["approval_id"]) != 0:
        print(f"FAILED: {plan.model_id} did not download and verify", file=sys.stderr)
        return 1
    model_dir = args.model_root / plan.model_id / approval["revision"]
    if not (model_dir / ".verified.json").is_file():
        print(f"FAILED: {model_dir} has no .verified.json; refusing to train on unverified weights", file=sys.stderr)
        return 1
    try:
        check_licence_file(model_dir, approval["licence_file_sha256"])
    except LicenceMismatch as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2

    build = [sys.executable, "scripts/build_assistant_sft_data.py", "--out", str(data_dir)]
    if hf_pinned is not None:
        build += ["--hf-pinned", str(hf_pinned), "--hf-root", str(args.model_root)]
    if args.boundary_clean:
        build.append("--boundary-clean")
    if _run(build) != 0:
        return 1
    if args.boundary_clean:
        problems = boundary_problems(data_dir)
        if problems:
            print("REFUSED: the training data is not boundary-clean: " + "; ".join(problems), file=sys.stderr)
            return 2
        print("boundary-clean data verified (rule 63.7): no trade records, no HF rows, rescan clean")
    shutil.copyfile(data_dir / "train.jsonl", run_dir / "train.jsonl")

    from ml.experiment_tracker import ExperimentStore
    from ml.finetune.colab_qlora import make_trainer
    from ml.finetune.pipeline import FineTuneConfig, LoraHyperparameters, TrainingDataset, run_finetune

    asset = _register_training_asset(run_dir / "train.jsonl", approval, hf_pinned)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True)
    config = FineTuneConfig(
        base_model_id=plan.model_id,
        datasets=(TrainingDataset("hopefx-assistant-sft", asset),),
        author=args.author,
        git_commit=commit.stdout.strip(),
        output_dir=str(run_dir),
        lora=LoraHyperparameters(
            r=plan.lora_r, alpha=plan.lora_alpha, dropout=0.05, target_modules=plan.target_modules,
            learning_rate=plan.learning_rate, epochs=max(1, args.epochs), batch_size=plan.micro_batch, max_seq_len=plan.max_seq_len,
        ),
    )  # fmt: skip
    store = ExperimentStore(run_dir / "ledger" / "runs.jsonl")
    try:
        result = run_finetune(
            config, store, trainer=make_trainer(plan, model_dir, data_dir / "eval.jsonl"), hardware=f"colab {gpu_name}"
        )
    except Exception as exc:  # recorded, never hidden: the summary says it failed
        (run_dir / "summary.json").write_text(json.dumps({"status": "FAILED", "error": repr(exc)}, indent=2) + "\n")
        print(f"FAILED: {exc!r}", file=sys.stderr)
        return 1
    _write_summary(run_dir, plan, approval, result, data_dir, hf_pinned, gpu_name)
    return 0


def boundary_problems(data_dir: Path) -> list[str]:
    """``build_assistant_sft_data.verify_boundary_manifest``: why this data may not leave; empty if it may."""
    scripts = str(REPO_ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from build_assistant_sft_data import verify_boundary_manifest

    return verify_boundary_manifest(data_dir)


def _versions() -> dict[str, str]:
    from importlib import metadata

    out = {"python": platform.python_version()}
    for pkg in ("torch", "transformers", "peft", "bitsandbytes", "accelerate"):
        try:
            out[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            out[pkg] = "not installed"
    return out


def _write_summary(run_dir, plan, approval, result, data_dir, hf_pinned, gpu_name) -> None:  # pragma: no cover
    data = json.loads((data_dir / "data_manifest.json").read_text(encoding="utf-8"))
    m = dict(result.metrics)
    summary = {
        "status": "TRAINED",
        "size": plan.size,
        "model": plan.model_id,
        "approval_id": approval["approval_id"],
        "run_id": result.run_id,
        "gpu": gpu_name,
        "versions": _versions(),
        "metrics": m,
        "boundary_clean": (data.get("boundary") or {}).get("boundary_clean") is True,
        "data": data,
        "hf_pinned": json.loads(hf_pinned.read_text())["datasets"] if hf_pinned else [],
        "hf_refused": json.loads(hf_pinned.read_text())["refused"] if hf_pinned else [],
        "adapter_dir": str(run_dir / "adapter"),
        "not_done": [
            "the adapter is not registered, promoted or served; nothing reads it",
            "it is not wired into signals, orders or risk",
            "held-out loss measures fit to HOPEFX-style answers, not factual accuracy or safety",
        ],
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    better = m["adapter_eval_loss"] < m["base_eval_loss"]
    lines = [
        f"# Assistant fine-tune {plan.size} ({plan.model_id})",
        "",
        f"Held-out loss: base {m['base_eval_loss']:.4f} -> fine-tuned {m['adapter_eval_loss']:.4f} "
        f"({'lower, better fit' if better else 'NOT lower'}) on {int(m['eval_examples'])} held-out examples.",
        f"Trained {int(m['train_examples'])} examples, {int(m['train_tokens']):,} tokens, "
        f"{m['train_seconds'] / 3600:.2f} h at {m['tokens_per_second']:.0f} tokens/s; peak GPU {m['peak_vram_gb']:.1f} GB.",
        f"Approval: {approval['approval_id']}. Run id: {result.run_id}. Adapter: {run_dir / 'adapter'}.",
        "",
        "Not registered, not promoted, not wired into trading.",
    ]
    (run_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())

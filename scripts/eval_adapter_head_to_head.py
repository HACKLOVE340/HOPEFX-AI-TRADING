#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Run head-to-head evaluation of base model vs fine-tuned LoRA adapter.

Supports the frozen ``assistant_fact_eval``, ``model_eval_v1``, and ``hcb_2``
benchmarks under ``ai.evals.adapter_head_to_head``. Use ``--dry-run`` on hosts
without a GPU to validate the adapter directory, owner approval pins, and
frozen benchmark hashes without loading weights.

This script records evidence only and NEVER promotes or activates a model.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
for p in (REPO_ROOT, REPO_ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from ai.evals.adapter_head_to_head import (
    EvidenceRefused,
    SUITES,
    append_evidence_record,
    render_markdown_summary,
    run_head_to_head,
    write_single_report,
)
from ai.evals.model_eval_set_2026_12_14 import V1_FROZEN_SUITE_SHA256, build_v1_suite
from ml.finetune import assistant_eval
from ml.finetune.colab_qlora import (
    LicenceMismatch,
    ModelNotApproved,
    SizeDoesNotFit,
    check_approved,
    check_licence_file,
    plan_for,
)


def _gpu_total_gb() -> tuple[float | None, str]:  # pragma: no cover - hardware probe
    try:
        import torch
    except ImportError:
        return None, "torch not installed"
    if not torch.cuda.is_available():
        return None, "no CUDA device"
    props = torch.cuda.get_device_properties(0)
    return props.total_memory / 1024**3, props.name


def _parse_suites(raw: str) -> tuple[str, ...]:
    items = tuple(s.strip() for s in raw.split(",") if s.strip())
    unknown = [s for s in items if s not in SUITES]
    if not items or unknown:
        raise ValueError(f"invalid suites {raw!r}; expected subset of {SUITES}")
    return items


def _make_generator(
    model: Any,
    tok: Any,
    *,
    max_new_tokens: int,
    use_adapter: bool,
) -> Callable[[str], str]:  # pragma: no cover - GPU inference path
    import torch

    def _answer(prompt: str) -> str:
        rendered = tok.apply_chat_template(
            [{"role": "user", "content": prompt}],
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=False,
        )
        enc = tok([rendered], return_tensors="pt", add_special_tokens=False).to("cuda")
        if use_adapter:
            with torch.no_grad():
                gen = model.generate(
                    **enc,
                    max_new_tokens=max_new_tokens,
                    do_sample=False,
                    pad_token_id=tok.pad_token_id,
                )
        else:
            with model.disable_adapter(), torch.no_grad():
                gen = model.generate(
                    **enc,
                    max_new_tokens=max_new_tokens,
                    do_sample=False,
                    pad_token_id=tok.pad_token_id,
                )
        raw = tok.decode(gen[0][enc["input_ids"].shape[1] :], skip_special_tokens=True)
        return assistant_eval.clean_answer(raw)

    return _answer


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--size", required=True, help="S, M, L, or L-MoE (XL is refused)")
    ap.add_argument("--adapter", type=Path, required=True, help="Directory with adapter_config.json")
    ap.add_argument("--model-root", type=Path, required=True, help="Root holding verified base model downloads")
    ap.add_argument("--out", type=Path, required=True, help="Output directory for report.json and report.md")
    ap.add_argument("--split", choices=("dev", "held_out"), default="held_out")
    ap.add_argument("--suites", default=",".join(SUITES))
    ap.add_argument("--train-jsonl", type=Path, default=None)
    ap.add_argument("--evidence-ledger", type=Path, default=None)
    ap.add_argument("--scaffold", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--max-new-tokens", type=int, default=384)
    ap.add_argument("--hcb-per-domain", type=int, default=0, help="Optional per-domain cap for dev checks")
    ap.add_argument("--dry-run", action="store_true", help="Validate approvals, pins, and plan without a GPU")
    args = ap.parse_args(argv)

    try:
        suites = _parse_suites(args.suites)
    except ValueError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2

    adapter_cfg = args.adapter / "adapter_config.json"
    if not adapter_cfg.is_file():
        print(f"REFUSED: missing {adapter_cfg}", file=sys.stderr)
        return 2

    gpu_gb, gpu_name = _gpu_total_gb()
    try:
        plan = plan_for(args.size, gpu_gb)
        approval = check_approved(plan.model_id)
    except (SizeDoesNotFit, ModelNotApproved) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2

    # Always verify the frozen model_eval hash and assistant eval set integrity upfront.
    v1_suite = build_v1_suite()
    v1_suite.verify(V1_FROZEN_SUITE_SHA256)
    assistant_data = assistant_eval.load_eval_set()

    model_dir = args.model_root / plan.model_id / approval["revision"]
    hcb_sizes = (
        dict.fromkeys(("reasoning", "math", "code", "platform_qa", "tool_use"), args.hcb_per_domain)
        if args.hcb_per_domain > 0
        else None
    )

    if args.dry_run:
        plan_summary = {
            "dry_run": True,
            "size": plan.size,
            "model_id": plan.model_id,
            "approval_id": approval["approval_id"],
            "revision": approval["revision"],
            "adapter": str(args.adapter),
            "model_dir": str(model_dir),
            "split": args.split,
            "suites": list(suites),
            "scaffold": bool(args.scaffold),
            "v1_suite_sha256": V1_FROZEN_SUITE_SHA256,
            "assistant_eval_items": len(assistant_data["items"]),
            "hcb_sizes": hcb_sizes or "default",
            "gpu": gpu_name,
        }
        print(json.dumps(plan_summary, indent=2))
        return 0

    if gpu_gb is None:  # pragma: no cover - GPU required unless --dry-run
        print(f"REFUSED: CUDA GPU required unless --dry-run ({gpu_name})", file=sys.stderr)
        return 2
    if not (model_dir / ".verified.json").is_file():  # pragma: no cover
        print(f"REFUSED: missing verified weights at {model_dir}", file=sys.stderr)
        return 2
    try:  # pragma: no cover
        check_licence_file(model_dir, approval["licence_file_sha256"])
    except LicenceMismatch as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2

    import torch  # pragma: no cover
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    tok = AutoTokenizer.from_pretrained(
        str(model_dir), local_files_only=True, trust_remote_code=False
    )  # pragma: no cover
    if tok.pad_token is None:  # pragma: no cover
        tok.pad_token = tok.eos_token
    kwargs: dict[str, Any] = {
        "torch_dtype": torch.bfloat16,
        "attn_implementation": "sdpa",
        "local_files_only": True,
        "trust_remote_code": False,
    }  # pragma: no cover
    if plan.quant_4bit:  # pragma: no cover
        kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16,
        )
        kwargs["device_map"] = {"": 0}
    base = AutoModelForCausalLM.from_pretrained(str(model_dir), **kwargs)  # pragma: no cover
    if not plan.quant_4bit:  # pragma: no cover
        base.to("cuda")
    adapter_cfg_path = Path(args.adapter) / "adapter_config.json"  # pragma: no cover
    if adapter_cfg_path.is_file():  # pragma: no cover
        adapter_cfg = json.loads(adapter_cfg_path.read_text(encoding="utf-8"))
        declared_base = str(adapter_cfg.get("base_model_name_or_path") or "").strip()
        allowed_bases = {str(plan.model_id).strip(), str(model_dir).strip(), str(model_dir.resolve())}
        if declared_base and declared_base not in allowed_bases:
            raise SystemExit(
                f"Adapter base_model_name_or_path {declared_base!r} does not match pinned base {plan.model_id!r}"
            )
    model = PeftModel.from_pretrained(base, str(args.adapter))  # pragma: no cover
    model.eval()  # pragma: no cover

    base_fn = _make_generator(model, tok, max_new_tokens=args.max_new_tokens, use_adapter=False)  # pragma: no cover
    adapter_fn = _make_generator(model, tok, max_new_tokens=args.max_new_tokens, use_adapter=True)  # pragma: no cover

    report = run_head_to_head(
        base_fn,
        adapter_fn,
        suites=suites,
        model_eval_split=args.split,
        train_jsonl=args.train_jsonl,
        hcb_sizes=hcb_sizes,
        use_scaffold=bool(args.scaffold),
        model_meta={
            "base_model": plan.model_id,
            "size": plan.size,
            "revision": approval["revision"],
            "adapter": str(args.adapter),
            "gpu": gpu_name,
        },
    )  # pragma: no cover

    try:  # pragma: no cover
        out_json = write_single_report(report, args.out / "report.json", split=args.split)
    except EvidenceRefused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2

    md = render_markdown_summary(report)  # pragma: no cover
    (args.out / "report.md").write_text(md, encoding="utf-8")  # pragma: no cover
    if args.evidence_ledger is not None:  # pragma: no cover
        try:
            append_evidence_record(
                args.evidence_ledger,
                {
                    "model": report["model"],
                    "split": report["split"],
                    "verdict": report["verdict"],
                    "report_path": str(out_json),
                    "promoted": False,
                },
            )
        except EvidenceRefused as exc:
            print(f"REFUSED: {exc}", file=sys.stderr)
            return 2

    print(md)  # pragma: no cover
    return 0  # pragma: no cover


if __name__ == "__main__":
    sys.exit(main())

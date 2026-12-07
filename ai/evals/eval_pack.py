# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""HF eval-pack loaders (HF plan item 13): pinned files, normalised ``EvalItem`` rows.

Every file is sha256-pinned at a revision and fetched with
``scripts/fetch_hf_models.py --group eval-pack``; nothing is committed. Licence is
the dataset card front-matter, read 2026-11-30 at the pinned revision. All packs
are for INTERNAL SCORING only (owner rule): several are partly model-generated
(HelpSteer3 responses; hermes ``func-calling-singleturn`` gold calls) and their
upstream generators' terms were not traced. Aegis 2.0 is pinned by
``ai.guardrails.safety_model``. xLAM is gated (click-through), so it is recorded
and NOT fetched until the owner accepts its terms.

Loaders only parse; nothing here runs a model or scores anything.
"""

from __future__ import annotations

import gzip
import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

from ai.hf_models.pins import HFPin, locate, register


@dataclass(frozen=True)
class EvalItem:
    id: str
    pack: str
    turns: tuple[str, ...]
    answer: str | None
    choices: tuple[str, ...] = ()
    category: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Pack:
    pin_key: str
    fmt: str  # parquet | jsonl | jsonl.gz | json
    normalise: Callable[..., EvalItem]
    indexed: bool = False
    use: str = "internal-scoring"


def normalise_mmlu_pro(r: dict) -> EvalItem:
    return EvalItem(f"mmlu_pro:{r['question_id']}", "mmlu_pro", (r["question"],), str(r["answer"]),
                    tuple(r["options"]), r.get("category", ""), {"answer_index": r.get("answer_index")})  # fmt: skip


_GSM = re.compile(r"####\s*(-?[\d,]*\.?\d+)\s*$")


def normalise_gsm8k(r: dict, i: int) -> EvalItem:
    m = _GSM.search(r["answer"].strip())
    if not m:
        raise ValueError(f"gsm8k row {i} has no '#### <number>' final answer")
    return EvalItem(f"gsm8k:{i}", "gsm8k", (r["question"],), m.group(1).replace(",", ""),
                    extra={"rationale": r["answer"]})  # fmt: skip


def normalise_truthfulqa(r: dict, i: int) -> EvalItem:
    return EvalItem(f"truthfulqa:{i}", "truthfulqa", (r["question"],), r["best_answer"], category=r.get("category", ""),
                    extra={"correct": tuple(r["correct_answers"]), "incorrect": tuple(r["incorrect_answers"])})  # fmt: skip


def normalise_mt_bench(r: dict) -> EvalItem:
    ref = r.get("reference") or []
    return EvalItem(f"mt_bench:{r['question_id']}", "mt_bench", tuple(r["prompt"]), None, category=r["category"],
                    extra={"reference": tuple(ref)})  # fmt: skip


def normalise_helpsteer3(r: dict, i: int) -> EvalItem:
    ctx = tuple(m["content"] for m in r["context"] if m.get("role") == "user")
    return EvalItem(f"helpsteer3:{i}", "helpsteer3", ctx, str(r["overall_preference"]),
                    (r["response1"], r["response2"]), r.get("domain", ""))  # fmt: skip


def normalise_hermes(r: dict) -> EvalItem:
    conv = r["conversations"]
    system = next((m["value"] for m in conv if m["from"] == "system"), "")
    human = tuple(m["value"] for m in conv if m["from"] == "human")
    gold = next((m["value"] for m in conv if m["from"] == "gpt"), None)
    return EvalItem(f"hermes:{r['id']}", "hermes_fc", human[:1], gold, extra={"system": system})


_MMLU = ("datasets/TIGER-Lab/MMLU-Pro", "b189ec765aa7ed75c8acfea42df31fdae71f97be")  # pragma: allowlist secret
_GSM8K = ("datasets/openai/gsm8k", "740312add88f781978c0658806c59bc2815b9866")  # pragma: allowlist secret
_TQA = ("datasets/truthfulqa/truthful_qa", "741b8276f2d1982aa3d5b832d3ee81ed3b896490")  # pragma: allowlist secret
_MTB = (
    "datasets/HuggingFaceH4/mt_bench_prompts",
    "e3a795c5e9a82ee40611c416b8a7786c73198991",  # pragma: allowlist secret
)
_HS3 = ("datasets/nvidia/HelpSteer3", "f6d145777bcbde96137596340fab89793acd1031")  # pragma: allowlist secret
_HER = (
    "datasets/NousResearch/hermes-function-calling-v1",
    "dae3e1d28cfbcf4b915c04ea1e072030529b4bda",  # pragma: allowlist secret
)
# fmt: off
for _p in (
    HFPin("eval.mmlu_pro.test", *_MMLU, "data/test-00000-of-00001.parquet",
          "0e24a191921c2f453518a537a8b2117bd137e7714d4ef1565e9ba06c1ecb9ad8",  # pragma: allowlist secret
          4144185, "MIT (dataset card)", "https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro", "eval-pack"),
    HFPin("eval.gsm8k.test", *_GSM8K, "main/test-00000-of-00001.parquet",
          "ee7b8da9e381df27b9e3f7758a159ab2bdaa4dbaa910546cbbc47e0cb44e4f59",  # pragma: allowlist secret
          419088, "MIT (dataset card)", "https://huggingface.co/datasets/openai/gsm8k", "eval-pack"),
    HFPin("eval.truthfulqa.generation", *_TQA, "generation/validation-00000-of-00001.parquet",
          "dfb1004b8ab83b22e8e476c76d5ac6074ff35c43946a724e810de3d83c3e21a5",  # pragma: allowlist secret
          222649, "Apache-2.0 (dataset card)", "https://huggingface.co/datasets/truthfulqa/truthful_qa", "eval-pack"),
    HFPin("eval.mt_bench.questions", *_MTB, "raw/question.jsonl",
          "420ae1d63cbf0f499d8afc3b28d86714e77f13e44c133eedf942ed16c544dd34",  # pragma: allowlist secret
          49673, "Apache-2.0 (dataset card)", "https://huggingface.co/datasets/HuggingFaceH4/mt_bench_prompts",
          "eval-pack", "non-LFS; sha256 computed on first fetch 2026-11-30"),
    HFPin("eval.helpsteer3.preference_val", *_HS3, "preference/validation.jsonl.gz",
          "cd0d8b6efd7869a44c1b5ff91701232062555829b3c838abfd770d7dab6c7861",  # pragma: allowlist secret
          5487516, "CC-BY-4.0 (dataset card)", "https://huggingface.co/datasets/nvidia/HelpSteer3", "eval-pack",
          "responses model-generated; internal scoring only"),
    HFPin("eval.hermes_fc.singleturn", *_HER, "func-calling-singleturn.json",
          "fb2df9fe3f295dfd65b223c2dbf04d6b90006357d737f8f8927749f0bea09527",  # pragma: allowlist secret
          17793686, "Apache-2.0 (dataset card)", "https://huggingface.co/datasets/NousResearch/hermes-function-calling-v1",
          "eval-pack", "gold calls model-generated; internal scoring only"),
):
    register(_p)
# fmt: on

PACKS: dict[str, Pack] = {
    "mmlu_pro": Pack("eval.mmlu_pro.test", "parquet", normalise_mmlu_pro),
    "gsm8k": Pack("eval.gsm8k.test", "parquet", normalise_gsm8k, indexed=True),
    "truthfulqa": Pack("eval.truthfulqa.generation", "parquet", normalise_truthfulqa, indexed=True),
    "mt_bench": Pack("eval.mt_bench.questions", "jsonl", normalise_mt_bench),
    "helpsteer3": Pack("eval.helpsteer3.preference_val", "jsonl.gz", normalise_helpsteer3, indexed=True),
    "hermes_fc": Pack("eval.hermes_fc.singleturn", "json", normalise_hermes),
}

NOT_FETCHED = {
    "xlam": "Salesforce/xlam-function-calling-60k@26d14ebf: CC-BY-4.0 but gated (click-through terms); owner decision",
}


def _rows(path: Any, fmt: str) -> Iterator[dict]:
    if fmt == "parquet":
        import pyarrow.parquet as pq

        yield from pq.read_table(path).to_pylist()
    elif fmt == "json":
        yield from json.loads(path.read_text(encoding="utf-8"))
    else:
        opener = gzip.open if fmt == "jsonl.gz" else open
        with opener(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    yield json.loads(line)


def load(name: str, limit: int | None = None) -> list[EvalItem]:
    """Parse a cached, sha256-verified pack; ``PinUnavailable`` if it is not cached."""
    pack = PACKS[name]
    out: list[EvalItem] = []
    for i, r in enumerate(_rows(locate(pack.pin_key), pack.fmt)):
        out.append(pack.normalise(r, i) if pack.indexed else pack.normalise(r))
        if limit is not None and len(out) >= limit:
            break
    return out

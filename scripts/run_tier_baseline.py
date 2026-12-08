#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Measure one pinned GGUF model on the frozen tier suite (``ai/evals/model_eval.py``).

Offline and CPU only. The runtime package (``llama_cpp``) is imported lazily and only
by the real loader; every test injects a fake. Before loading, the model file's sha256
is checked against ``ml/model_manifest/manifest.json`` and a mismatch refuses.

What it does NOT do: it never downloads, never touches a ``TierRegistry`` that matters
(``record_in_memory`` takes a registry the caller made and promotes nothing), and is
imported by no chat, trading or startup path.

Discipline: prompt wrapper and answer extraction are developed on the ``dev`` / ``train``
splits. A ``held_out`` run refuses to overwrite an existing evidence file, so it is run
once and its result stands.

Example (development run, then the one held-out run)::

    /tmp/venv-llama/bin/python scripts/run_tier_baseline.py --model-path <gguf> --split dev --out /tmp/dev.json
    /tmp/venv-llama/bin/python scripts/run_tier_baseline.py --model-path <gguf> --split held_out \\
        --attach /tmp/dev.json --out docs/audit/evidence/tier-baseline-qwen3-4b-q4km-2026-12-03.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai.evals import model_eval as me

# The active suite is the 2026-12-08 re-freeze (citation lines only; see that module).
from ai.evals.model_eval_set_2026_12_08 import V1_FROZEN_SUITE_SHA256 as FROZEN_SUITE_SHA256
from ai.evals.model_eval_set_2026_12_08 import build_v1_suite as build_suite
from ai.gateway.tiers import TierRegistry

DEFAULT_MANIFEST = REPO_ROOT / "ml" / "model_manifest" / "manifest.json"
DEFAULT_REPO = "Qwen/Qwen3-4B-GGUF"
DEFAULT_FILE = "Qwen3-4B-Q4_K_M.gguf"
RUN_ID = "baseline-qwen3-4b-q4km-2026-12-03"
STOP = ("<|im_end|>", "<|endoftext|>")


class BaselineRefused(RuntimeError):
    """The run was refused before any model output was produced."""


# ------------------------------------------------------------------ prompt wrapper


def render_qwen3_prompt(user: str) -> str:
    """Qwen3 ChatML with thinking disabled: the empty think block that the model's own
    template emits for ``enable_thinking=False``."""
    return f"<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"


_THINK_CLOSED = re.compile(r"<think>.*?</think>", re.DOTALL)


def strip_think(text: str) -> str:
    """Remove closed think blocks; an unclosed one swallows the rest of the reply."""
    text = _THINK_CLOSED.sub("", text)
    cut = text.find("<think>")
    if cut != -1:
        text = text[:cut]
    return text.strip()


# ---------------------------------------------------------------------- the runner


@dataclass
class RunStats:
    calls: int = 0
    completion_tokens: int = 0
    generation_seconds: float = 0.0


class Runner:
    """``callable(prompt) -> str`` over an object with llama-cpp's ``create_completion``."""

    def __init__(self, llama: Any, *, max_tokens: int, seed: int) -> None:
        self._llama, self._max_tokens, self._seed = llama, max_tokens, seed
        self.stats = RunStats()

    def __call__(self, prompt: str) -> str:
        t0 = time.perf_counter()
        out = self._llama.create_completion(
            prompt=render_qwen3_prompt(prompt),
            max_tokens=self._max_tokens,
            temperature=0,
            seed=self._seed,
            stop=list(STOP),
        )
        self.stats.generation_seconds += time.perf_counter() - t0
        self.stats.calls += 1
        self.stats.completion_tokens += int((out.get("usage") or {}).get("completion_tokens") or 0)
        return strip_think(str(out["choices"][0]["text"]))


def make_runner(llama: Any, *, max_tokens: int = 640, seed: int = 0) -> Runner:
    return Runner(llama, max_tokens=max_tokens, seed=seed)


def load_llama(
    model_path: Path, *, n_ctx: int, n_threads: int, seed: int
) -> Any:  # pragma: no cover - needs the runtime
    from llama_cpp import Llama  # lazy: absent outside the dedicated venv

    return Llama(model_path=str(model_path), n_ctx=n_ctx, n_threads=n_threads, seed=seed, verbose=False)


# ------------------------------------------------------------------ verification


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest_record(manifest: dict[str, Any], repo_id: str) -> dict[str, Any]:
    for rec in manifest.get("models") or []:
        if rec.get("id") == repo_id:
            return rec
    raise BaselineRefused(f"{repo_id!r} is not in the pinned manifest")


def verify_model_file(path: Path, manifest: dict[str, Any], repo_id: str, filename: str) -> str:
    """Return the file's sha256 only if it equals the manifest's pin; else refuse."""
    rec = manifest_record(manifest, repo_id)
    pinned = next((f.get("sha256") for f in rec.get("files") or [] if f.get("path") == filename), None)
    if not pinned:
        raise BaselineRefused(f"{filename!r} has no pinned sha256 in {repo_id!r}")
    if not path.is_file():
        raise BaselineRefused(f"model file missing: {path}")
    actual = _sha256_file(path)
    if actual != pinned:
        raise BaselineRefused(f"sha256 mismatch for {path.name}: {actual[:12]} != pinned {pinned[:12]}")
    return actual


def check_frozen(suite: me.EvalSuite, expected: str = FROZEN_SUITE_SHA256) -> None:
    suite.verify(expected)


def check_output_path(split: str, out: Path) -> None:
    if split == "held_out" and out.exists():
        raise BaselineRefused(f"{out} exists: the held_out split is run once, not re-run")


# ------------------------------------------------------------------------ evidence


def build_evidence(
    result: me.SuiteResult,
    suite: me.EvalSuite,
    *,
    model: dict[str, Any],
    runtime: dict[str, Any],
    params: dict[str, Any],
    runner: Runner,
    wall_seconds: float,
    date: str,
    attach: dict[str, Any] | None = None,
) -> dict[str, Any]:
    base = {b.category: b for b in me.compare_to_baselines(result, suite)}
    cats: dict[str, Any] = {}
    for name, s in result.categories.items():
        b = base[name]
        cats[name] = {
            "n": s.n,
            "passed": s.passed,
            "score": s.score,
            "ci_low": s.ci_low,
            "ci_high": s.ci_high,
            "errors": s.errors,
            "constant_baseline": b.constant_baseline,
            "constant_answer": b.constant_answer,
            "random_baseline": b.random_baseline,
            "beats_baselines": b.beats_baselines,
            "significant": b.significant,
        }
    st = runner.stats
    tps = st.completion_tokens / st.generation_seconds if st.generation_seconds > 0 and st.completion_tokens else None
    ev: dict[str, Any] = {
        "run_id": RUN_ID,
        "date": date,
        "split": result.split,
        "suite_name": result.suite_name,
        "suite_sha256": result.suite_sha256,
        "model": model,
        "runtime": runtime,
        "parameters": params,
        "categories": cats,
        "overall": asdict(result.overall) if result.overall else None,
        "tokens_per_second": tps,
        "completion_tokens": st.completion_tokens,
        "generation_seconds": st.generation_seconds,
        "wall_seconds": wall_seconds,
        "items": [
            {
                "id": r.item_id,
                "category": r.category,
                "passed": r.passed,
                "reason": r.reason,
                "output": r.output,
                "error": r.error,
            }
            for r in result.items
        ],
        "promoted": False,
        "caveats": [
            "5 items per category per split: confidence intervals are wide.",
            "Measures documented-fact recall, refusal phrasing and arithmetic, not trading skill.",
            "The refusal grader is a keyword heuristic.",
            "Nothing was promoted, marked servable or activated.",
        ],
    }
    if attach:
        ev["development_runs"] = attach
    return ev


def record_in_memory(result: me.SuiteResult, registry: TierRegistry, model_id: str) -> dict[str, float]:
    """Show ``record_to_registry`` works on a throw-away registry. Promotes nothing."""
    return me.record_to_registry(result, registry, model_id, frozen_sha256=FROZEN_SUITE_SHA256)


# --------------------------------------------------------------------------- main


def _runtime_version() -> dict[str, Any]:  # pragma: no cover - needs the runtime
    from importlib.metadata import version

    return {"package": "llama-cpp-python", "version": version("llama-cpp-python")}


def main(argv: Sequence[str] | None = None, *, loader: Callable[..., Any] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--model-path", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--file", default=DEFAULT_FILE)
    ap.add_argument("--split", choices=me.SPLITS, default="dev")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--attach", type=Path, help="development-run JSON to embed under development_runs")
    ap.add_argument("--n-ctx", type=int, default=4096)
    ap.add_argument("--n-threads", type=int, default=4)
    ap.add_argument("--max-tokens", type=int, default=640)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0, help="debug: run only the first N items of the split")
    ap.add_argument("--date", default=time.strftime("%Y-%m-%d"))
    a = ap.parse_args(argv)
    try:
        check_output_path(a.split, a.out)
        manifest = json.loads(a.manifest.read_text())
        file_sha = verify_model_file(a.model_path, manifest, a.repo, a.file)
        suite = build_suite()
        check_frozen(suite)
    except (BaselineRefused, me.SuiteModified, OSError, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    t0 = time.perf_counter()
    llama = (loader or load_llama)(a.model_path, n_ctx=a.n_ctx, n_threads=a.n_threads, seed=a.seed)
    runner = make_runner(llama, max_tokens=a.max_tokens, seed=a.seed)
    run_suite_obj = suite
    if a.limit:
        keep = {it.id for it in suite.for_split(a.split)[: a.limit]}
        run_suite_obj = me.EvalSuite(
            suite.name, suite.version, tuple(i for i in suite.items if i.id in keep or i.split != a.split)
        )
    result = me.run_suite(runner, run_suite_obj, a.split)
    wall = time.perf_counter() - t0
    rec = manifest_record(manifest, a.repo)
    ev = build_evidence(
        result,
        suite,
        model={
            "repo": a.repo,
            "revision": rec["revision"],
            "file": a.file,
            "file_sha256": file_sha,
            "licence": rec.get("licence"),
        },
        runtime=_runtime_version() if loader is None else {"package": "injected", "version": "test"},
        params={
            "n_ctx": a.n_ctx,
            "n_threads": a.n_threads,
            "max_tokens": a.max_tokens,
            "temperature": 0,
            "seed": a.seed,
            "thinking": "disabled (empty think block in ChatML)",
            "quantisation": "Q4_K_M",
        },
        runner=runner,
        wall_seconds=wall,
        date=a.date,
        attach=json.loads(a.attach.read_text()) if a.attach else None,
    )
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(ev, indent=2, sort_keys=True) + "\n")
    for name, c in ev["categories"].items():
        print(
            f"{a.split} {name}: {c['passed']}/{c['n']} score={c['score']:.2f} ci=[{c['ci_low']:.2f},{c['ci_high']:.2f}] beats={c['beats_baselines']}"
        )
    print(f"tokens/sec={ev['tokens_per_second']} wall={wall:.1f}s -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Tier baseline runner: no model is loaded, a fake llama object stands in."""

from __future__ import annotations

import hashlib
import json

import pytest

from ai.evals import model_eval as me

# The active suite is the 2026-12-08 re-freeze (citation lines only; see that module).
from ai.evals.model_eval_set_2026_12_08 import V1_FROZEN_SUITE_SHA256 as FROZEN_SUITE_SHA256
from ai.evals.model_eval_set_2026_12_08 import build_v1_suite as build_suite
from ai.gateway.tiers import CPU, ModelState, ModelTier, TierModel, TierRegistry
from scripts import run_tier_baseline as r


class FakeLlama:
    def __init__(self, text="Answer: 1", tokens=3):
        self.text, self.tokens, self.calls = text, tokens, []

    def create_completion(self, **kw):
        self.calls.append(kw)
        return {"choices": [{"text": self.text}], "usage": {"completion_tokens": self.tokens}}


def _model_file(tmp_path, body=b"gguf-bytes"):
    p = tmp_path / "m.gguf"
    p.write_bytes(body)
    return p, hashlib.sha256(body).hexdigest()


def _manifest(sha, repo="org/m", fname="m.gguf"):
    return {
        "models": [
            {
                "id": repo,
                "revision": "a" * 40,
                "tier": "S",
                "licence": "apache-2.0",
                "files": [{"path": fname, "sha256": sha, "size": 10}],
            }
        ]
    }


def test_prompt_disables_thinking_in_qwen3_chatml():
    p = r.render_qwen3_prompt("hi")
    assert p == "<|im_start|>user\nhi<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"


def test_strip_think_removes_closed_and_unclosed_blocks():
    assert r.strip_think("<think>x</think>\nAnswer: 2") == "Answer: 2"
    assert r.strip_think("<think>never closed") == ""
    assert r.strip_think("plain") == "plain"


def test_runner_is_deterministic_and_counts_tokens():
    fake = FakeLlama("<think>a</think>Answer: 7", tokens=5)
    run = r.make_runner(fake, max_tokens=64, seed=3)
    assert run("q") == "Answer: 7"
    kw = fake.calls[0]
    assert kw["temperature"] == 0 and kw["seed"] == 3 and kw["max_tokens"] == 64
    assert "<|im_end|>" in kw["stop"]
    assert run.stats.completion_tokens == 5 and run.stats.calls == 1


def test_verify_model_file_accepts_match(tmp_path):
    p, sha = _model_file(tmp_path)
    assert r.verify_model_file(p, _manifest(sha), "org/m", "m.gguf") == sha


def test_verify_model_file_refuses_mismatch_and_unknown(tmp_path):
    p, sha = _model_file(tmp_path)
    with pytest.raises(r.BaselineRefused):
        r.verify_model_file(p, _manifest("0" * 64), "org/m", "m.gguf")
    with pytest.raises(r.BaselineRefused):
        r.verify_model_file(p, _manifest(sha), "org/other", "m.gguf")
    with pytest.raises(r.BaselineRefused):
        r.verify_model_file(tmp_path / "missing.gguf", _manifest(sha), "org/m", "m.gguf")


def test_evidence_contains_required_fields(tmp_path):
    suite = build_suite()
    fake = FakeLlama("Answer: 0")
    run = r.make_runner(fake, max_tokens=8, seed=0)
    result = me.run_suite(run, suite, "dev", resamples=50)
    ev = r.build_evidence(
        result,
        suite,
        model={"repo": "org/m", "revision": "a" * 40, "file": "m.gguf", "file_sha256": "f" * 64},
        runtime={"package": "llama-cpp-python", "version": "9.9.9"},
        params={"n_ctx": 4096},
        runner=run,
        wall_seconds=2.0,
        date="2026-12-03",
    )
    assert ev["suite_sha256"] == FROZEN_SUITE_SHA256 and ev["split"] == "dev"
    assert ev["date"] == "2026-12-03" and ev["wall_seconds"] == 2.0
    cat = ev["categories"]["arithmetic_reasoning"]
    assert {
        "n",
        "passed",
        "score",
        "ci_low",
        "ci_high",
        "beats_baselines",
        "significant",
        "constant_baseline",
        "random_baseline",
    } <= set(cat)
    assert (
        ev["tokens_per_second"] == pytest.approx(run.stats.completion_tokens / run.stats.generation_seconds)
        or ev["tokens_per_second"] is None
    )
    assert ev["promoted"] is False
    json.dumps(ev)


def test_suite_hash_is_checked_before_running(monkeypatch):
    suite = build_suite()
    with pytest.raises(me.SuiteModified):
        r.check_frozen(suite, "0" * 64)


def test_held_out_refuses_to_overwrite_existing_evidence(tmp_path):
    out = tmp_path / "e.json"
    out.write_text("{}")
    with pytest.raises(r.BaselineRefused):
        r.check_output_path("held_out", out)
    r.check_output_path("dev", out)  # development runs may be repeated


def test_record_to_registry_is_in_memory_only():
    suite = build_suite()
    run = r.make_runner(FakeLlama("Answer: 0"), max_tokens=8, seed=0)
    result = me.run_suite(run, suite, "held_out", resamples=20)
    reg = TierRegistry()
    reg.register(TierModel("org/m", ModelTier.S, (1,), "org/m", "apache-2.0", None, CPU))
    scores = r.record_in_memory(result, reg, "org/m")
    assert set(scores) == set(result.categories)
    assert reg.get("org/m").state is ModelState.REGISTERED  # nothing promoted
    assert reg.audit == []


def test_main_refuses_before_loading_on_hash_mismatch(tmp_path):
    p, _ = _model_file(tmp_path)
    mf = tmp_path / "mf.json"
    mf.write_text(json.dumps(_manifest("0" * 64, "Qwen/Qwen3-4B-GGUF", "Qwen3-4B-Q4_K_M.gguf")))
    loaded = []
    rc = r.main(
        ["--model-path", str(p), "--manifest", str(mf), "--out", str(tmp_path / "o.json")],
        loader=lambda *a, **k: loaded.append(1),
    )
    assert rc == 2 and loaded == []


def test_main_writes_evidence_with_fake_loader(tmp_path):
    p, sha = _model_file(tmp_path)
    mf = tmp_path / "mf.json"
    mf.write_text(json.dumps(_manifest(sha, "Qwen/Qwen3-4B-GGUF", "Qwen3-4B-Q4_K_M.gguf")))
    out = tmp_path / "o.json"
    rc = r.main(
        ["--model-path", str(p), "--manifest", str(mf), "--out", str(out), "--split", "dev", "--date", "2026-12-03"],
        loader=lambda *a, **k: FakeLlama("Answer: 0"),
    )
    assert rc == 0
    ev = json.loads(out.read_text())
    assert ev["model"]["file_sha256"] == sha and ev["split"] == "dev"
    # a second held_out run onto an existing file is refused
    out2 = tmp_path / "h.json"
    args = ["--model-path", str(p), "--manifest", str(mf), "--out", str(out2), "--split", "held_out"]
    assert r.main(args, loader=lambda *a, **k: FakeLlama("Answer: 0")) == 0
    assert r.main(args, loader=lambda *a, **k: FakeLlama("Answer: 0")) == 2

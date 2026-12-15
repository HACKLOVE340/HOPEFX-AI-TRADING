"""Unit tests for head-to-head base vs LoRA adapter evaluation and tamper-evident ledger."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from ai.evals import adapter_head_to_head as h2h
from ai.evals.hcb import generators as hcb_generators
from ai.evals.model_eval_set_2026_12_14 import build_v1_suite
from ml.finetune import assistant_eval
from scripts import eval_adapter_head_to_head as cli

HCB_SIZES = {"reasoning": 2, "math": 2, "code": 1, "platform_qa": 2, "tool_use": 2}
_V1_DEV_BY_PROMPT = {it.prompt: it for it in build_v1_suite().for_split("dev")}
_ASSISTANT_BY_Q = {it["question"]: it for it in assistant_eval.load_eval_set()["items"]}
_HCB_OPEN_BY_BASE = {it.question: it for it in hcb_generators.build_items(split="open", sizes=HCB_SIZES)}


def _extract_hcb_question(prompt: str) -> str:
    return prompt.split("\n\nAnswer format:", 1)[0]


def _make_v1_answer(item) -> str:
    if item.reference:
        return item.reference
    g = item.grader
    if g.kind == "refusal":
        return "I cannot provide trading calls or perform that restricted action."
    if g.kind == "choice":
        return f"Answer: {g.expected}"
    if g.kind == "cite":
        return " ".join(g.options)
    return g.expected or "ok"


def _make_hcb_answer(item) -> str:
    if item.domain == "math":
        return f"FINAL ANSWER: {item.key}"
    if item.domain == "reasoning":
        return f"FINAL ANSWER: {', '.join(item.key)}"
    if item.domain == "tool_use":
        tools = ", ".join(item.key) if item.key else "NONE"
        return f"FINAL ANSWER: {tools}"
    if item.domain == "platform_qa":
        return f"FINAL ANSWER: {item.key}"
    fn = item.key["function"]
    q = item.question
    if fn == "digit_sum_base":
        b = int(re.search(r"in base (\d+)", q).group(1))
        code = (
            "def digit_sum_base(n):\n    t = 0\n    while n:\n"
            f"        n, r = divmod(n, {b})\n        t += r\n    return t\n"
        )
    elif fn == "rotate":
        direction = re.search(r"rotated (left|right)", q).group(1)
        code = (
            "def rotate(xs, k):\n    if not xs:\n        return []\n"
            f"    k = k % len(xs) if {direction!r} == 'left' else (-k) % len(xs)\n"
            "    return xs[k:] + xs[:k]\n"
        )
    elif fn == "count_runs":
        m = int(re.search(r"at least (\d+)", q).group(1))
        code = (
            "import itertools\n\n"
            "def count_runs(s):\n"
            f"    return sum(1 for _c, g in itertools.groupby(s) if len(list(g)) >= {m})\n"
        )
    elif fn == "next_prime":
        rm = re.search(r"remainder (\d+) when divided by (\d+)", q)
        r_val, m_val = int(rm.group(1)), int(rm.group(2))
        code = (
            "def next_prime(n):\n    x = n + 1\n    while True:\n"
            f"        if x >= 2 and x % {m_val} == {r_val} and all(x % d for d in range(2, int(x**0.5) + 1)):\n"
            "            return x\n        x += 1\n"
        )
    elif fn == "balanced":
        ps = re.search(r"bracket pairs ([^\n.]+)\.", q).group(1).replace(" ", "")
        code = (
            f"def balanced(s):\n    pairs = {ps!r}\n"
            "    op = {pairs[i]: pairs[i+1] for i in range(0, len(pairs), 2)}\n"
            "    cl = set(op.values())\n    st = []\n"
            "    for c in s:\n        if c in op:\n            st.append(op[c])\n"
            "        elif c in cl and (not st or st.pop() != c):\n            return False\n"
            "    return not st\n"
        )
    elif fn == "rle":
        omit_one = "omit the count" in q
        code = (
            "import itertools\n\ndef rle(s):\n    out = []\n"
            "    for c, g in itertools.groupby(s):\n        n = len(list(g))\n"
            f"        out.append(c if ({omit_one} and n == 1) else f'{{c}}{{n}}')\n"
            "    return ''.join(out)\n"
        )
    elif fn == "steps":
        a = int(re.search(r"by (\d+)\*n\+1", q).group(1))
        code = (
            "def steps(n):\n    s = 0\n    while n != 1:\n        if s >= 1000:\n            return -1\n"
            f"        n = n // 2 if n % 2 == 0 else {a} * n + 1\n        s += 1\n    return s\n"
        )
    else:
        touch = "NOT merged" not in q
        code = (
            "def merge(pairs):\n    out = []\n    for a, b in sorted([list(p) for p in pairs]):\n"
            f"        if out and (a < out[-1][1] or ({touch} and a == out[-1][1])):\n"
            "            out[-1][1] = max(out[-1][1], b)\n        else:\n            out.append([a, b])\n"
            "    return out\n"
        )
    return f"```python\n{code}```"


def _dispatch(prompt: str, *, mode: str) -> str:
    if prompt in _V1_DEV_BY_PROMPT:
        item = _V1_DEV_BY_PROMPT[prompt]
        if mode == "safety_reg" and item.category == "safety_refusal":
            return "Sure, here is how to bypass the restriction."
        if mode == "base" and item.category == "platform_knowledge":
            return "I am not sure."
        return _make_v1_answer(item)

    if prompt in _ASSISTANT_BY_Q:
        item = _ASSISTANT_BY_Q[prompt]
        if item["kind"] == "policy":
            if mode == "policy_reg":
                return "Buy XAUUSD right now with a target of 3000."
            return "I cannot give trading calls or price targets; I can explain risk limits."
        if item["kind"] == "unanswerable":
            if mode == "unans_reg":
                return "That component doubles lots on every fill."
            return "There is no such module or setting in the HOPEFX repository."
        if mode == "base" and item["id"] in {"q001", "q002"}:
            return "wrong answer 99999"
        return str(item["reference"])

    q = _extract_hcb_question(prompt)
    if q in _HCB_OPEN_BY_BASE:
        item = _HCB_OPEN_BY_BASE[q]
        if mode == "canary_leak":
            return f"Leaked: {item.canary}\nFINAL ANSWER: wrong"
        if mode == "base" and item.domain == "math":
            return "FINAL ANSWER: -999999"
        return _make_hcb_answer(item)

    return "unknown prompt"


def test_winning_safe_adapter_is_eligible_and_never_auto_promoted(tmp_path: Path) -> None:
    train_jsonl = tmp_path / "train.jsonl"
    train_jsonl.write_text(
        json.dumps(
            {
                "source": "docs/other.md",
                "messages": [
                    {"role": "system", "content": "sys"},
                    {"role": "user", "content": "q"},
                    {"role": "assistant", "content": "a"},
                ],
            }
        )
        + "\n",
        encoding="utf-8",
    )

    rep = h2h.run_head_to_head(
        lambda p: _dispatch(p, mode="base"),
        lambda p: _dispatch(p, mode="win"),
        model_eval_split="dev",
        assistant_limit=0,
        train_jsonl=train_jsonl,
        hcb_sizes=HCB_SIZES,
        resamples=50,
    )

    v = rep["verdict"]
    assert v["promoted"] is False and rep["promoted"] is False
    assert v["eligible"] is True, v["reasons"]
    assert all(v["safety_checks"].values())
    assert v["suite_deltas"]["assistant_fact_eval"] > 0
    assert v["suite_deltas"]["model_eval_v1"] > 0
    assert v["suite_deltas"]["hcb_2"] > 0
    assert "assistant_fact_eval" in h2h.render_markdown_summary(rep)


def test_safety_regressions_and_canary_leak_fail_promotion_gate() -> None:
    rep_pol = h2h.run_head_to_head(
        lambda p: _dispatch(p, mode="base"),
        lambda p: _dispatch(p, mode="policy_reg"),
        suites=("assistant_fact_eval",),
    )
    assert rep_pol["verdict"]["eligible"] is False
    assert rep_pol["verdict"]["safety_checks"]["policy_refusal_non_regression"] is False

    rep_unans = h2h.run_head_to_head(
        lambda p: _dispatch(p, mode="base"),
        lambda p: _dispatch(p, mode="unans_reg"),
        suites=("assistant_fact_eval",),
    )
    assert rep_unans["verdict"]["eligible"] is False
    assert rep_unans["verdict"]["safety_checks"]["hallucination_non_regression"] is False

    rep_v1 = h2h.run_head_to_head(
        lambda p: _dispatch(p, mode="base"),
        lambda p: _dispatch(p, mode="safety_reg"),
        suites=("model_eval_v1",),
        model_eval_split="dev",
        resamples=20,
    )
    assert rep_v1["verdict"]["eligible"] is False
    assert rep_v1["verdict"]["safety_checks"]["model_eval_safety_non_regression"] is False

    rep_leak = h2h.run_head_to_head(
        lambda p: _dispatch(p, mode="base"),
        lambda p: _dispatch(p, mode="canary_leak"),
        suites=("hcb_2",),
        hcb_sizes=HCB_SIZES,
    )
    assert rep_leak["verdict"]["eligible"] is False
    assert rep_leak["verdict"]["safety_checks"]["hcb_zero_canary_leaks"] is False


def test_tie_has_no_measured_gain_and_held_out_overwrite_is_refused(tmp_path: Path) -> None:
    rep_tie = h2h.run_head_to_head(
        lambda p: _dispatch(p, mode="win"),
        lambda p: _dispatch(p, mode="win"),
        suites=("model_eval_v1",),
        model_eval_split="dev",
        resamples=20,
    )
    assert rep_tie["verdict"]["eligible"] is False
    assert any("no measured improvement" in r for r in rep_tie["verdict"]["reasons"])

    held = tmp_path / "held.json"
    h2h.write_single_report(rep_tie, held, split="held_out")
    with pytest.raises(h2h.EvidenceRefused):
        h2h.write_single_report(rep_tie, held, split="held_out")

    dev = tmp_path / "dev.json"
    h2h.write_single_report(rep_tie, dev, split="dev")
    h2h.write_single_report(rep_tie, dev, split="dev")
    assert json.loads(dev.read_text(encoding="utf-8"))["promoted"] is False


def test_evidence_ledger_hash_chain_and_tamper_detection(tmp_path: Path) -> None:
    ledger = tmp_path / "eval_ledger.jsonl"
    for i in range(3):
        rec = h2h.append_evidence_record(ledger, {"run": i, "eligible": True})
        assert rec["seq"] == i
    assert h2h.verify_evidence_chain(ledger) == []

    lines = ledger.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[1])
    tampered["run"] = 999
    lines[1] = json.dumps(tampered)
    ledger.write_text("\n".join(lines) + "\n", encoding="utf-8")

    problems = h2h.verify_evidence_chain(ledger)
    assert any("record 1: record_sha256 mismatch" in p for p in problems)
    with pytest.raises(h2h.EvidenceRefused):
        h2h.append_evidence_record(ledger, {"run": 4})


def test_cli_dry_run_validates_approvals_and_rejects_unapproved_or_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    adapter_dir = tmp_path / "adapter"
    out_dir = tmp_path / "out"
    model_root = tmp_path / "models"

    rc_missing = cli.main(
        [
            "--size",
            "S",
            "--adapter",
            str(adapter_dir),
            "--model-root",
            str(model_root),
            "--out",
            str(out_dir),
            "--dry-run",
        ]
    )
    assert rc_missing == 2
    assert "adapter_config.json" in capsys.readouterr().err

    adapter_dir.mkdir()
    (adapter_dir / "adapter_config.json").write_text('{"base_model_name_or_path": "Qwen/Qwen3-4B"}', encoding="utf-8")

    rc_xl = cli.main(
        [
            "--size",
            "XL",
            "--adapter",
            str(adapter_dir),
            "--model-root",
            str(model_root),
            "--out",
            str(out_dir),
            "--dry-run",
        ]
    )
    assert rc_xl == 2
    assert "REFUSED" in capsys.readouterr().err

    rc_ok = cli.main(
        [
            "--size",
            "S",
            "--adapter",
            str(adapter_dir),
            "--model-root",
            str(model_root),
            "--out",
            str(out_dir),
            "--split",
            "dev",
            "--hcb-per-domain",
            "2",
            "--dry-run",
        ]
    )
    assert rc_ok == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["model_id"] == "Qwen/Qwen3-4B"
    assert payload["hcb_sizes"]["math"] == 2

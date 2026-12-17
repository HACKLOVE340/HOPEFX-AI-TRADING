"""The assistant LoRA on Colab: approvals, size checks, data filters, HF licence pinning.

Owner approval 2026-12-14 (ml/model_manifest/owner_approvals.json). Torch is not needed:
the trainer itself only runs on the Colab GPU; everything that decides WHETHER it runs,
and on WHAT data, is tested here.
"""

from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

import build_assistant_sft_data as sft
import fetch_model_manifest as fetch
import pin_hf_sft_datasets as pin

from ml.finetune import colab_qlora as cq

CUTOFF = dt.date(2024, 7, 10)


# --------------------------------------------------------------------------- approvals and sizes


def test_xl_has_no_plan_and_is_refused():
    with pytest.raises(cq.SizeDoesNotFit, match="XL"):
        cq.plan_for("XL")


@pytest.mark.parametrize("size", ["S", "M", "L", "L-MoE"])
def test_every_planned_size_fits_an_a100_40gb_and_is_approved(size):
    plan = cq.plan_for(size)
    cq.check_fits(plan, 39.4)  # an A100 40 GB reports about 39.4 GiB
    assert plan.est_vram_gb < plan.min_gpu_gb <= 39.4
    entry = cq.check_approved(plan.model_id)
    assert entry["approval_id"] == "owner-2026-12-14-colab-assistant-lora"


@pytest.mark.parametrize("size", ["S", "M", "L", "L-MoE"])
def test_an_a100_80gb_gets_the_80gb_profile_and_it_fits(size):
    plan = cq.plan_for(size, 79.2)  # an A100 80 GB reports about 79.2 GiB
    assert plan is cq.SIZE_PLANS_80GB[size]
    assert plan.max_seq_len == 4096
    cq.check_fits(plan, 79.2)
    assert plan.est_vram_gb < plan.min_gpu_gb <= 79.2
    small = cq.SIZE_PLANS[size]
    # Same model, rank and learning rate; same effective batch; never a smaller token budget.
    assert (plan.model_id, plan.lora_r, plan.learning_rate) == (small.model_id, small.lora_r, small.learning_rate)
    assert plan.micro_batch * plan.grad_accum == small.micro_batch * small.grad_accum
    assert plan.max_train_tokens >= small.max_train_tokens
    assert cq.check_approved(plan.model_id)["approval_id"] == "owner-2026-12-14-colab-assistant-lora"


@pytest.mark.parametrize("gb", [None, 39.4, 69.9])
def test_a_40gb_or_unknown_gpu_gets_the_40gb_profile(gb):
    assert cq.plan_for("S", gb) is cq.SIZE_PLANS["S"]


def test_an_l4_gets_the_24gb_profile_for_s_and_it_fits():
    plan = cq.plan_for("S", 22.0)  # an L4 reports about 22 GiB
    assert plan is cq.SIZE_PLANS_24GB["S"]
    assert plan.quant_4bit and plan.max_seq_len == 1024 and plan.micro_batch == 1
    assert plan.micro_batch * plan.grad_accum == 16
    cq.check_fits(plan, 22.0)
    assert plan.est_vram_gb < plan.min_gpu_gb <= 22.0
    assert cq.check_approved(plan.model_id)["approval_id"] == "owner-2026-12-14-colab-assistant-lora"


@pytest.mark.parametrize("size", ["M", "L", "L-MoE"])
def test_bigger_sizes_are_refused_on_an_l4_with_a_pointer_to_s(size):
    plan = cq.plan_for(size, 22.0)
    with pytest.raises(cq.SizeDoesNotFit, match="only size S fits"):
        cq.check_fits(plan, 22.0)


def test_an_a100_40gb_still_gets_the_40gb_s_plan():
    assert cq.plan_for("S", 39.4) is cq.SIZE_PLANS["S"]


def test_the_notebook_says_jobs_need_no_gpu_and_s_runs_on_an_l4():
    nb = json.loads((REPO / "notebooks" / "colab_train_all.ipynb").read_text(encoding="utf-8"))
    top = "".join(nb["cells"][0]["source"])
    assert "need no GPU" in top and "L4" in top and "size S works on an L4" in top
    # The job cells must not need a GPU: nothing before the fine-tune section imports torch or checks CUDA.
    fine_tune_start = next(i for i, c in enumerate(nb["cells"]) if "RUN_FINETUNE" in "".join(c["source"]))
    for cell in nb["cells"][:fine_tune_start]:
        src = "".join(cell["source"])
        if cell["cell_type"] == "code":
            assert "torch" not in src and "cuda" not in src.lower() and "A100" not in src


def test_the_32b_model_stays_4bit_on_80gb():
    assert cq.plan_for("L", 79.2).quant_4bit is True


def test_xl_is_refused_even_on_80gb():
    with pytest.raises(cq.SizeDoesNotFit, match="XL"):
        cq.plan_for("XL", 79.2)


def test_the_32b_model_is_refused_on_a_24gb_gpu_and_without_a_gpu():
    plan = cq.plan_for("L")
    with pytest.raises(cq.SizeDoesNotFit, match="at least 36"):
        cq.check_fits(plan, 24.0)
    with pytest.raises(cq.SizeDoesNotFit, match="no CUDA GPU"):
        cq.check_fits(plan, None)


def test_the_235b_model_is_not_in_the_approval_record():
    with pytest.raises(cq.ModelNotApproved):
        cq.check_approved("Qwen/Qwen3-235B-A22B")


def test_an_approval_at_another_revision_is_refused(tmp_path):
    appr = json.loads(cq.APPROVALS.read_text())
    appr["models"][0]["revision"] = "0" * 40
    p = tmp_path / "a.json"
    p.write_text(json.dumps(appr))
    with pytest.raises(cq.ModelNotApproved, match="revision"):
        cq.check_approved(appr["models"][0]["id"], approvals=p)


def test_the_approval_record_cites_the_owner_and_matches_the_manifest():
    appr = json.loads(cq.APPROVALS.read_text())
    manifest = {m["id"]: m for m in json.loads(cq.MANIFEST.read_text())["models"]}
    assert {m["id"] for m in appr["models"]} == {
        "Qwen/Qwen3-4B",
        "Qwen/Qwen3-8B",
        "Qwen/Qwen3-32B",
        "Qwen/Qwen3-30B-A3B",
    }
    for m in appr["models"]:
        assert manifest[m["id"]]["licence"] == "apache-2.0"
        assert manifest[m["id"]]["licence_file_read"] is True
        assert manifest[m["id"]]["licence_file_sha256"] == m["licence_file_sha256"]
    assert any(msg["text"].startswith("approve everything") for msg in appr["owner_messages"])
    assert any("235B" in x for x in appr["scope"]["not_approved"])


def test_the_licence_file_must_be_the_approved_one(tmp_path):
    with pytest.raises(cq.LicenceMismatch, match="missing"):
        cq.check_licence_file(tmp_path, "a" * 64)
    (tmp_path / "LICENSE").write_text("Some other licence")
    with pytest.raises(cq.LicenceMismatch, match="sha256"):
        cq.check_licence_file(tmp_path, "a" * 64)
    import hashlib

    cq.check_licence_file(tmp_path, hashlib.sha256(b"Some other licence").hexdigest())


def test_the_time_estimate_respects_the_token_budget():
    plan = cq.plan_for("L")
    assert cq.estimate_hours(plan, 10**9) == pytest.approx(plan.max_train_tokens / plan.est_tokens_per_s / 3600)


class _FakeTok:
    """Character-level 'tokenizer' with a ChatML-like template."""

    def apply_chat_template(self, msgs, tokenize=False, add_generation_prompt=False, enable_thinking=False):
        text = "".join(f"<{m['role']}>{m['content']}</{m['role']}>" for m in msgs)
        return text + ("<assistant>" if add_generation_prompt else "")

    def __call__(self, text, add_special_tokens=False):
        return {"input_ids": [ord(c) for c in text]}


def test_only_the_assistant_turn_is_trained_on():
    rec = {"messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "Q?"},
                        {"role": "assistant", "content": "the answer"}]}  # fmt: skip
    enc, counts = cq.encode_examples(_FakeTok(), [rec], 4096)
    labels = enc[0]["labels"]
    prompt_len = len("<system>S</system><user>Q?</user><assistant>")
    assert all(x == -100 for x in labels[:prompt_len])
    assert "".join(chr(x) for x in labels[prompt_len:]).startswith("the answer")
    assert counts["template_mismatch"] == 0
    _, short = cq.encode_examples(_FakeTok(), [rec], 10)
    assert short["no_answer_left_after_truncation"] == 1


# --------------------------------------------------------------------------- the data builder


def _repo(tmp_path: Path) -> Path:
    (tmp_path / "ml" / "benchmark").mkdir(parents=True)
    (tmp_path / "ml" / "benchmark" / "data.py").write_text("FROZEN_TEST_START = dt.date(2024, 7, 10)\n")
    (tmp_path / "examples" / "results").mkdir(parents=True)
    (tmp_path / "examples" / "results" / "trades.csv").write_text(
        "entry_date,exit_date,entry_price,exit_price,stop_price,tp_price,size_oz,gross_pnl,commission,net_pnl,equity,result\n"
        "2020-01-02,2020-01-06,1500.0,1520.0,1490.0,1520.0,1,20,1,19,100019,win\n"
        "2024-07-09,2024-07-12,2400.0,2380.0,2390.0,2420.0,1,-20,1,-21,99998,loss\n"
        "2025-01-02,2025-01-03,2600.0,2610.0,2590.0,2610.0,1,10,1,9,100007,win\n"
    )
    docs = tmp_path / "docs"
    docs.mkdir()
    for i in range(30):
        (docs / f"guide{i}.md").write_text(
            f"# Guide {i}\n\n## Purpose\n\nThis section explains part {i} of the platform in enough words to keep.\n"
        )
    (docs / "leak.md").write_text(
        "# Leak\n\n## Keys\n\nThe deploy used api_key = 'abcdefghijklmnopqrstuvwx' for the broker connection here.\n"
        "## Contact\n\nWrite to someone@example.com about this broker account for the platform today.\n"
        "## Prices\n\nOn 2025-03-03 XAUUSD traded at 2,912.40 according to this note about the feed status.\n"
    )
    (tmp_path / "ai").mkdir()
    (tmp_path / "ai" / "mod.py").write_text(
        '"""A module that explains something useful about the assistant platform here."""\n'
    )
    return tmp_path


def test_the_builder_drops_sealed_window_trades_secrets_and_personal_data(tmp_path):
    repo = _repo(tmp_path / "repo")
    m = sft.build(repo, tmp_path / "out")
    rows = [
        json.loads(x) for s in ("train", "eval") for x in (tmp_path / "out" / f"{s}.jsonl").read_text().splitlines()
    ]
    text = "\n".join(r["messages"][1]["content"] + r["messages"][2]["content"] for r in rows)
    assert "1500" in text  # the 2020 trade is kept
    assert "2024-07-12" not in text and "2025-01-02" not in text  # trades touching the sealed window are not
    assert "abcdefghijklmnop" not in text and "someone@example.com" not in text and "2,912.40" not in text
    assert m["dropped"]["sealed_window"] >= 3  # two trades and one doc section
    assert m["dropped"]["secret_shaped"] == 1 and m["dropped"]["personal_data_shaped"] == 1
    assert any(r["kind"] == "policy" for r in rows)
    assert all(r["messages"][0]["content"] == sft.SYSTEM_PROMPT for r in rows if not r["kind"].startswith("tool_"))
    # Tool-calling rows add the presence's live tool instruction after the same system prompt.
    tool_rows = [r for r in rows if r["kind"].startswith("tool_")]
    assert tool_rows and all(r["messages"][0]["content"].startswith(sft.SYSTEM_PROMPT + "\n\n") for r in tool_rows)


def test_a_source_file_is_wholly_train_or_wholly_eval(tmp_path):
    repo = _repo(tmp_path / "repo")
    sft.build(repo, tmp_path / "out")
    split_of: dict[str, set[str]] = {}
    for s in ("train", "eval"):
        for line in (tmp_path / "out" / f"{s}.jsonl").read_text().splitlines():
            r = json.loads(line)
            if r["kind"] in ("docs", "code", "routing"):
                split_of.setdefault(r["source"], set()).add(s)
    assert split_of and all(len(v) == 1 for v in split_of.values())
    assert any(v == {"eval"} for v in split_of.values())


def test_routing_examples_reads_split_routing_table_without_duplicating_docs(tmp_path):
    repo = _repo(tmp_path / "repo")
    (repo / "CLAUDE.md").write_text("| Where is X? | In `x.py` (primary). |\n", encoding="utf-8")
    (repo / "docs" / "ai").mkdir(parents=True)
    (repo / "docs" / "ai" / "CLAUDE_ROUTING.md").write_text(
        "# Routing\n\n## Section\n\n"
        "| Where is X? | Duplicate shadow that must be skipped. |\n"
        "| Where is Y? | In `y.py` — explained with enough text to pass any minimum length check. |\n"
        "| Where is Y? | Second distinct row for Y in the same file, kept verbatim. |\n",
        encoding="utf-8",
    )
    routing = list(sft.routing_examples(repo))
    assert [(e.source, e.question, e.answer) for e in routing] == [
        ("CLAUDE.md", "In HOPEFX: Where is X?", "In `x.py` (primary)."),
        (
            "docs/ai/CLAUDE_ROUTING.md",
            "In HOPEFX: Where is Y?",
            "In `y.py` — explained with enough text to pass any minimum length check.",
        ),
        (
            "docs/ai/CLAUDE_ROUTING.md",
            "In HOPEFX: Where is Y?",
            "Second distinct row for Y in the same file, kept verbatim.",
        ),
    ]
    assert all(e.source != "docs/ai/CLAUDE_ROUTING.md" for e in sft.doc_examples(repo))
    assert len(list(sft.routing_examples(REPO))) >= 175


@pytest.mark.parametrize(
    ("text", "touches"),
    [
        ("Gold closed at 2,381.40 on 2024-08-01", True),
        ("XAUUSD 2,400 in Aug 2024", True),
        ("BTC 61000.50 in 2025", True),
        ("gold 1800.25 on 2024-07-09", False),
        ("risk note dated 2026-12-06 with no price", False),
        ("gold at 1950.5 in March 2023", False),
    ],
)
def test_sealed_window_detection(text, touches):
    assert sft.touches_sealed_window(text, CUTOFF) is touches


def test_hf_rows_are_converted_only_when_their_shape_is_known(tmp_path):
    assert sft.hf_row_to_pair({"question": "Q", "answer": "A", "context": "C"}) == ("Q\n\nContext:\nC", "A")
    assert sft.hf_row_to_pair(
        {"messages": [{"role": "user", "content": "u"}, {"role": "assistant", "content": "a"}]}
    ) == ("u", "a")
    assert sft.hf_row_to_pair({"foo": "bar"}) is None
    base = tmp_path / "root" / "datasets" / "org" / "ds" / ("a" * 40)
    base.mkdir(parents=True)
    rows = [
        {"instruction": f"Explain item {i} clearly", "output": f"Item {i} is explained here at length " * 3}
        for i in range(5)
    ]
    rows.append({"weird": 1})
    (base / "d.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    pinned = tmp_path / "pinned.json"
    pinned.write_text(json.dumps({"datasets": [{"id": "org/ds", "revision": "a" * 40, "max_examples": 3}]}))
    drops: Counter[str] = Counter()
    got = list(sft.hf_examples(pinned, tmp_path / "root", drops))
    assert len(got) == 3 and all(e.source == "hf:org/ds" for e in got)


# --------------------------------------------------------------------------- HF licence pinning


def _api(licence, *, gated=False, files=("data/train.parquet",)):
    return {
        "sha": "b" * 40,
        "gated": gated,
        "cardData": {"license": licence},
        "siblings": [{"rfilename": f, "size": 10, "lfs": {"sha256": "c" * 64}} for f in files]
        + [{"rfilename": "README.md", "size": 5, "blobId": "d" * 40}],
    }


ALLOW = frozenset({"apache-2.0", "mit", "cc-by-4.0", "cc0-1.0"})
CAND = {
    "id": "org/good",
    "area": "finance",
    "expected_licence": "apache-2.0",
    "include": ["*.parquet"],
    "max_examples": 10,
}


def test_a_permissive_dataset_is_pinned_with_only_its_selected_files():
    rec = pin.pin_one(CAND, _api("apache-2.0"), ALLOW)
    assert rec["revision"] == "b" * 40 and [f["path"] for f in rec["files"]] == ["data/train.parquet"]
    assert rec["purpose"] == "sft"


@pytest.mark.parametrize(
    ("cand", "api", "match"),
    [
        (CAND, _api("cc-by-sa-4.0"), "not allowed"),
        (CAND, _api("cc-by-nc-4.0"), "not allowed"),
        (CAND, _api("mit"), "differs from the expected"),
        (CAND, _api(None), "no licence"),
        (CAND, _api(["mit", "apache-2.0"]), "exactly one"),
        (CAND, _api("apache-2.0", gated="auto"), "gated"),
        (CAND, _api("apache-2.0", files=("x.txt",)), "no file matches"),
        ({**CAND, "id": "someone/dukascopy-ticks"}, _api("apache-2.0"), ""),
    ],
)
def test_a_dataset_failing_any_rule_is_refused(cand, api, match):
    with pytest.raises(pin.Refused, match=match):
        pin.pin_one(cand, api, ALLOW)


def test_the_pinned_file_is_fetchable_by_the_verified_fetch_script(tmp_path):
    cands = tmp_path / "c.json"
    cands.write_text(json.dumps({"training_licence_allowlist": sorted(ALLOW), "candidates": [CAND,
        {**CAND, "id": "org/bad", "expected_licence": "apache-2.0"}]}))  # fmt: skip
    apis = {"org/good": _api("apache-2.0"), "org/bad": _api("cc-by-nc-4.0")}
    out = pin.pin(cands, apis.__getitem__)
    assert [d["id"] for d in out["datasets"]] == ["org/good"]
    assert out["refused"][0]["id"] == "org/bad"
    p = tmp_path / "pinned.json"
    p.write_text(json.dumps(out))
    recs = fetch.select(fetch.load_manifest(p), [], [], ["org/good"])
    assert [r["id"] for r in recs] == ["org/good"]


def test_the_committed_candidate_list_obeys_its_own_rules():
    spec = json.loads((REPO / "ml" / "finetune" / "hf_sft_datasets.json").read_text())
    assert set(spec["training_licence_allowlist"]) <= ALLOW
    evals = {d["id"] for d in json.loads(cq.MANIFEST.read_text())["datasets"]}
    for c in spec["candidates"]:
        assert c["expected_licence"] in spec["training_licence_allowlist"]
        assert c["id"] not in evals  # no benchmark is trained on


# --------------------------------------------------------------------------- the CLI


def _cli(*args):
    return subprocess.run([sys.executable, str(REPO / "scripts" / "colab_finetune_assistant.py"), *args],
                          capture_output=True, text=True, cwd=REPO, check=False)  # fmt: skip


def test_the_cli_refuses_xl_and_an_output_inside_the_repo(tmp_path):
    r = _cli("--size", "XL", "--out", str(tmp_path), "--model-root", str(tmp_path / "m"), "--plan-only")
    assert r.returncode == 2 and "XL" in r.stderr
    r = _cli("--size", "S", "--out", str(REPO / "x"), "--model-root", str(tmp_path / "m"), "--plan-only")
    assert r.returncode == 2 and "outside the repository" in r.stderr


def test_the_cli_plan_only_prints_estimates_without_a_gpu(tmp_path):
    r = _cli("--size", "L", "--out", str(tmp_path), "--model-root", str(tmp_path / "m"), "--plan-only")
    assert r.returncode == 0 and "Qwen/Qwen3-32B" in r.stdout
    # No GPU here, so both profiles are shown.
    assert "estimate (40 GB profile)" in r.stdout and "estimate (80 GB profile)" in r.stdout
    r = _cli("--size", "S", "--out", str(tmp_path), "--model-root", str(tmp_path / "m"), "--plan-only")
    assert r.returncode == 0 and "estimate (24 GB profile)" in r.stdout

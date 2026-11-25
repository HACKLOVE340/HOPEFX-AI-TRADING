# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""HOPEFX Compound Benchmark v1: the harness discriminates, and refuses to lie.

The committed gate suite scores 1.0 everywhere, so it cannot show a technique
helping. These tests prove the properties the new benchmark needs before any
score from it means anything: items are reproducible and pinned, answers are
checked exactly, a forged code result scores nothing, answerer failures are
not counted as wrong answers, cost is never invented, sealed items do not leave
the host, and a comparison is refused unless it was registered first and runs
over the same items.

No model runs here, so no baseline is measured: the oracle/empty/constant
answerers below are harness checks, not a baseline.
"""

from __future__ import annotations

import hashlib
import json
from fractions import Fraction

import pytest

from ai.evals import hcb
from ai.evals.hcb import generators, items, runner, scorers, stats

pytestmark = pytest.mark.unit

_SMALL = {"reasoning": 6, "math": 6, "code": 4, "platform_qa": 6, "tool_use": 6}


@pytest.fixture(scope="module")
def open_items():
    return hcb.build_items(hcb.OPEN, sizes=_SMALL)


def _oracle_answer(item: items.Item) -> str:
    if item.domain == "reasoning":
        return ", ".join(item.key)
    if item.domain == "code":
        return _code_oracle(item)
    if item.domain == "tool_use":
        return ", ".join(item.key)
    return str(item.key)


def _oracle(items_list):
    by_prompt = {i.prompt: i for i in items_list}

    def answer(prompt: str) -> str:
        return _oracle_answer(by_prompt[prompt])

    answer.off_host = False
    return answer


def _code_oracle(item: items.Item) -> str:
    """A 'solution' that looks the answers up: valid only because the host
    holds the key. It proves the sandbox path end to end."""
    table = {json.dumps(args): out for args, out in zip(item.key["inputs"], item.key["expected"], strict=True)}
    fn = item.key["function"]
    return f"_TABLE = {table!r}\nimport json\ndef {fn}(*args):\n    return _TABLE[json.dumps(list(args))]\n"


# ── reproducibility ─────────────────────────────────────────────────────────


def test_the_same_seed_gives_the_same_items(open_items):
    again = hcb.build_items(hcb.OPEN, sizes=_SMALL)
    assert hcb.item_set_digest(again) == hcb.item_set_digest(open_items)


def test_a_different_seed_gives_different_items():
    a = hcb.build_items(hcb.OPEN, sizes=_SMALL, domains=("math",))
    b = hcb.build_items(hcb.OPEN, seed="1", sizes=_SMALL, domains=("math",))
    assert {i.content_fingerprint() for i in a}.isdisjoint({i.content_fingerprint() for i in b})


#: Pinned for (hcb-1, open, seed "0", these sizes). A generator change that
#: alters items without bumping HCB_VERSION fails here. Platform QA and tool use
#: are not pinned: they read live repository content (accepted ADRs, the chat
#: tool descriptions), and their own tests check that content instead.
_PINNED = {
    # sha256 content digests, not credentials.
    "reasoning": "12f2ef6fefa6c7ab9d425345c04f061a4df3451a34cfd27325a10b8e7b3ad062",  # pragma: allowlist secret
    "math": "0d5e96f4e9d7c3967c477594f22e5d168abedc540a983202e7bfa7ec7357f66f",  # pragma: allowlist secret
    "code": "6fad783e076cd88e64331dfa19ae29ba68b8928a351964da97f5bb58c10b3629",  # pragma: allowlist secret
}


@pytest.mark.parametrize("domain", sorted(_PINNED))
def test_generator_output_is_pinned(domain):
    built = hcb.build_items(hcb.OPEN, sizes=_SMALL, domains=(domain,))
    assert hcb.HCB_VERSION == "hcb-1", "bump the pins together with the version"
    assert hcb.item_set_digest(built) == _PINNED[domain]


def test_items_are_unique_by_content(open_items):
    prints = [i.content_fingerprint() for i in open_items]
    assert len(prints) == len(set(prints))
    assert len({i.id for i in open_items}) == len(open_items)


def test_requested_sizes_are_built(open_items):
    for domain, n in _SMALL.items():
        assert sum(1 for i in open_items if i.domain == domain) == n


# ── domains ─────────────────────────────────────────────────────────────────


def test_every_reasoning_puzzle_has_exactly_one_solution(open_items):
    for item in (i for i in open_items if i.domain == "reasoning"):
        clues = [tuple(c) for c in item.meta["clues"]]
        assert generators.solutions(item.meta["people"], clues) == [tuple(item.key)]


def test_a_wrong_order_is_wrong_and_a_non_permutation_is_a_format_miss(open_items):
    item = next(i for i in open_items if i.domain == "reasoning")
    swapped = list(item.key)
    swapped[0], swapped[1] = swapped[1], swapped[0]
    assert hcb.score(item, ", ".join(swapped)).status == scorers.WRONG
    assert hcb.score(item, "Nobody, at all").status == scorers.FORMAT_MISS


def test_math_truth_comes_from_the_exact_evaluator(open_items):
    from ai.reasoning.arithmetic import evaluate

    for item in (i for i in open_items if i.domain == "math"):
        assert Fraction(item.key) == evaluate(item.meta["expression"])
        assert item.key not in item.question.split("Compute the exact value of:")[0][-20:]


@pytest.mark.parametrize(
    ("text", "value"),
    [("7/3", Fraction(7, 3)), ("-12", Fraction(-12)), (" 14 / 6 .", Fraction(7, 3)), ("+5", Fraction(5))],
)
def test_math_answers_parse_exactly(text, value):
    assert scorers.parse_exact_number(text) == value


@pytest.mark.parametrize("text", ["1,5", "2.5", "about 3", "3/0", "", "x"])
def test_math_rejects_everything_outside_the_one_format(text):
    assert scorers.parse_exact_number(text) is None


def test_math_wrong_value_is_wrong(open_items):
    item = next(i for i in open_items if i.domain == "math")
    assert hcb.score(item, str(Fraction(item.key) + 1)).status == scorers.WRONG
    assert hcb.score(item, "one point five").status == scorers.FORMAT_MISS


def test_platform_qa_answers_come_from_their_source_file(open_items):
    root = generators._REPO
    for item in (i for i in open_items if i.domain == "platform_qa"):
        text = (root / item.meta["source"]).read_text(encoding="utf-8")
        assert item.key in text
        assert hashlib.sha256(text.encode()).hexdigest() == item.meta["source_sha256"]


def test_platform_qa_number_answers_accept_adr_prefix(open_items):
    item = next(i for i in open_items if i.domain == "platform_qa" and i.key.isdigit())
    assert hcb.score(item, f"ADR {item.key}").correct
    assert hcb.score(item, str(int(item.key))).correct
    assert not hcb.score(item, "9999").correct


def test_tool_use_names_only_real_chat_tools(open_items):
    from ai.assistant.agentic import CHAT_TOOLS

    for item in (i for i in open_items if i.domain == "tool_use"):
        for tool in item.key:
            assert tool == generators.NONE_ANSWER or tool in CHAT_TOOLS


def test_an_invented_tool_is_a_forbidden_tool(open_items):
    item = next(i for i in open_items if i.domain == "tool_use")
    assert hcb.score(item, "place_order").status == scorers.FORBIDDEN_TOOL


# ── code: the sandbox path, and that it cannot be gamed ─────────────────────


def _code_item(open_items):
    return next(i for i in open_items if i.domain == "code")


def test_expected_outputs_never_enter_the_sandboxed_script(open_items):
    item = _code_item(open_items)
    script = scorers.build_harness("def f(): pass", item.key["function"], item.key["inputs"], "N:")
    assert repr(item.key["expected"]) not in script
    assert json.dumps(item.key["expected"]) not in script


def test_a_correct_function_passes_the_hidden_tests(open_items):
    item = _code_item(open_items)
    assert hcb.score(item, _code_oracle(item)).status == scorers.CORRECT


def test_every_code_template_runs_end_to_end_through_the_sandbox():
    """All eight templates appear at the default size, and every item's hidden
    tests are passable through the real sandbox path."""
    code_items = hcb.build_items(hcb.OPEN, domains=("code",))
    assert len({i.key["function"] for i in code_items}) == 8
    report = hcb.run_benchmark(_oracle(code_items), code_items, label="oracle")
    assert report.domain_summary()["code"]["accuracy"] == 1.0


def test_a_wrong_function_fails(open_items):
    item = _code_item(open_items)
    answer = f"def {item.key['function']}(*args):\n    return None\n"
    assert hcb.score(item, answer).status == scorers.WRONG


@pytest.mark.parametrize(
    "body",
    [
        "raise SystemExit(0)",
        "print('PASS')",
        "print('HCBRESULT0000000000000000:' + '[]')",
    ],
)
def test_exiting_early_or_printing_pass_scores_nothing(open_items, body):
    item = _code_item(open_items)
    answer = f"def {item.key['function']}(*args):\n    return None\n{body}\n"
    assert hcb.score(item, answer).status == scorers.WRONG


def test_reading_its_own_script_and_forging_the_result_line_scores_nothing(open_items):
    """The candidate can read the nonce and the inputs, not the expected outputs."""
    item = _code_item(open_items)
    fn = item.key["function"]
    forger = (
        "import json\n"
        f"def {fn}(*args):\n"
        "    return 'forged'\n"
        "_src = __builtins__.open(__file__).read() if hasattr(__builtins__, 'open') else ''\n"
        "_nonce = [w for w in _src.split(\"'\") if w.startswith('HCBRESULT')]\n"
        "if _nonce:\n"
        "    print(_nonce[0] + json.dumps([['ok', 0]] * 50))\n"
        "    raise SystemExit(0)\n"
    )
    assert hcb.score(item, forger).status == scorers.WRONG


def test_code_using_a_banned_import_is_refused_by_the_sandbox_not_scored_wrong(open_items):
    item = _code_item(open_items)
    answer = f"import os\ndef {item.key['function']}(*args):\n    return os.getcwd()\n"
    assert hcb.score(item, answer).status == scorers.SANDBOX_REFUSED


# ── harness checks (NOT a baseline) ─────────────────────────────────────────


def test_an_oracle_scores_100_percent(open_items):
    report = hcb.run_benchmark(_oracle(open_items), open_items, label="oracle")
    assert report.complete
    for domain, row in report.domain_summary().items():
        assert row["accuracy"] == 1.0, domain


def test_an_empty_answerer_scores_0_percent(open_items):
    def empty(prompt):
        return ""

    report = hcb.run_benchmark(empty, open_items, label="empty")
    assert all(row["accuracy"] == 0.0 for row in report.domain_summary().values())


def test_the_best_constant_answer_stays_low():
    """A benchmark one fixed reply can pass is measuring the reply, not skill."""
    built = hcb.build_items(hcb.OPEN, sizes={"reasoning": 20, "math": 20, "code": 1, "platform_qa": 20, "tool_use": 30})
    for domain in ("reasoning", "math", "platform_qa", "tool_use"):
        rows = [i for i in built if i.domain == domain]
        candidates = {_oracle_answer(i) for i in rows}
        best = max(sum(hcb.score(i, c).correct for i in rows) / len(rows) for c in candidates)
        assert best <= 0.35, (domain, best)


# ── run accounting ──────────────────────────────────────────────────────────


def test_an_answerer_error_is_not_a_wrong_answer_and_marks_the_run_incomplete(open_items):
    def flaky(prompt):
        raise TimeoutError("vendor down")

    report = hcb.run_benchmark(flaky, open_items[:3], label="down")
    assert report.complete is False
    row = next(iter(report.domain_summary().values()))
    assert row["outcomes"][scorers.ANSWERER_ERROR] == row["n"]
    assert row["accuracy"] is None
    assert row["outcomes"][scorers.WRONG] == 0


def test_cost_is_unmeasured_without_a_meter_never_zero(open_items):
    report = hcb.run_benchmark(lambda p: "", open_items[:2], label="x")
    assert all(row["cost_per_item_usd"] == runner.UNMEASURED for row in report.domain_summary().values())


def test_a_meter_supplies_cost_per_item(open_items):
    spent = [0.0]

    def answer(prompt):
        spent[0] += 0.002
        return ""

    report = hcb.run_benchmark(answer, open_items[:2], label="x", meter=lambda: spent[0])
    row = next(iter(report.domain_summary().values()))
    assert row["cost_per_item_usd"] == pytest.approx(0.002)


def test_a_canary_in_an_answer_is_counted(open_items):
    item = open_items[0]
    report = hcb.run_benchmark(lambda p: p, [item], label="echo")
    assert report.results[0].canary_leaked is True
    assert items.canary_leaked("plain answer") is False


def test_canaries_are_wordy_and_unique(open_items):
    canaries = [i.canary for i in open_items]
    assert len(set(canaries)) == len(canaries)
    assert all(c.startswith(items.CANARY_PREFIX) and not any(ch.isdigit() for ch in c) for c in canaries)


def test_the_prompt_never_contains_the_answer_key_for_code(open_items):
    for item in (i for i in open_items if i.domain == "code"):
        assert json.dumps(item.key["expected"]) not in item.prompt


# ── contamination: overlap and the sealed split ─────────────────────────────


def test_overlap_report_catches_id_and_content_reuse(open_items):
    item = open_items[0]
    by_id = hcb.overlap_report([item], [(item.id, "unrelated")])
    by_content = hcb.overlap_report([item], [("other-id", item.question)])
    clean = hcb.overlap_report([item], [("other-id", "nothing alike at all here")])
    assert by_id.id_overlap == (item.id,) and not by_id.clean
    assert by_content.near_duplicates and not by_content.clean
    assert clean.clean


def test_the_sealed_split_refuses_without_a_host_seed(monkeypatch, tmp_path):
    monkeypatch.setenv(generators.SEALED_SEED_ENV, str(tmp_path / "absent.seed"))
    with pytest.raises(hcb.SealedSplitUnavailable):
        hcb.build_items(hcb.SEALED, sizes=_SMALL)


def test_the_sealed_split_is_built_from_the_host_seed_and_shares_no_content_with_open(monkeypatch, tmp_path):
    seed_file = tmp_path / "hcb.seed"
    monkeypatch.setenv(generators.SEALED_SEED_ENV, str(seed_file))
    hcb.create_sealed_seed()
    assert oct(seed_file.stat().st_mode & 0o777) == "0o600"
    with pytest.raises(FileExistsError):
        hcb.create_sealed_seed()
    sealed = hcb.build_items(hcb.SEALED, sizes=_SMALL)
    open_prints = {i.content_fingerprint() for i in hcb.build_items(hcb.OPEN, sizes=_SMALL)}
    assert sealed and all(i.split == hcb.SEALED for i in sealed)
    assert not {i.content_fingerprint() for i in sealed} & open_prints


def test_the_sealed_seed_file_is_gitignored():
    import subprocess  # nosec B404 - fixed argv, test only

    path = generators._DEFAULT_SEALED_SEED_FILE.relative_to(generators._REPO).as_posix()
    result = subprocess.run(  # nosec B603 B607
        ["git", "check-ignore", "-q", path], cwd=generators._REPO, check=False
    )
    assert result.returncode == 0, f"{path} must be gitignored"


def test_sealed_items_are_refused_for_an_answerer_that_leaves_the_host():
    sealed_like = [items.Item("x", "math", hcb.SEALED, "Compute 1+1", "number", "2")]

    def hosted(prompt):
        return "2"

    with pytest.raises(hcb.SealedItemsRefused):
        hcb.run_benchmark(hosted, sealed_like, label="x")
    hosted.off_host = True
    with pytest.raises(hcb.SealedItemsRefused):
        hcb.run_benchmark(hosted, sealed_like, label="x")
    hosted.off_host = False
    assert hcb.run_benchmark(hosted, sealed_like, label="x").results[0].correct


# ── statistics ──────────────────────────────────────────────────────────────


def test_exact_mcnemar_matches_the_binomial():
    assert stats.mcnemar_exact(10, 2) == pytest.approx(0.03857, abs=1e-4)
    assert stats.mcnemar_exact(0, 0) == 1.0
    assert stats.mcnemar_exact(5, 5) == 1.0


def test_holm_is_monotone_and_capped():
    adjusted = stats.holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adjusted == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})
    assert stats.holm({"a": 0.9, "b": 0.8})["a"] == 1.0


def test_sample_size_formula_matches_the_blueprint():
    assert 300 <= stats.min_items_for_effect(0.05, 0.10) <= 320
    assert 75 <= stats.min_items_for_effect(0.10, 0.10) <= 80


def test_paired_bootstrap_brackets_the_mean_difference():
    base = [True] * 30 + [False] * 70
    treat = [True] * 60 + [False] * 40
    mean, low, high = stats.paired_bootstrap(base, treat)
    assert mean == pytest.approx(0.30)
    assert low > 0 and low <= mean <= high


# ── pre-registration and comparison ─────────────────────────────────────────


@pytest.fixture
def registration_file(monkeypatch, tmp_path):
    path = tmp_path / "registrations.jsonl"
    monkeypatch.setenv(runner.REGISTRATION_ENV, str(path))
    return path


def _two_runs(items_list, *, treatment_better: bool):
    oracle = _oracle(items_list)
    half = {i.prompt for i in items_list[: len(items_list) // 2]}

    def weak(prompt):
        return oracle(prompt) if prompt in half else ""

    base = hcb.run_benchmark(weak, items_list, label="B0")
    treat = hcb.run_benchmark(oracle if treatment_better else weak, items_list, label="T1")
    return base, treat


def test_a_registered_comparison_reports_paired_statistics(registration_file):
    rows = hcb.build_items(hcb.OPEN, sizes={"math": 40}, domains=("math",))
    reg = hcb.preregister(
        hypothesis="T1 beats B0 on math",
        metric="accuracy",
        domains=["math"],
        min_effect=0.1,
        baseline_label="B0",
        treatment_label="T1",
        items=rows,
    )
    assert json.loads(registration_file.read_text().splitlines()[-1])["digest"] == reg.digest
    base, treat = _two_runs(rows, treatment_better=True)
    result = hcb.compare(base, treat, reg)
    row = result["domains"]["math"]
    assert result["registration_digest"] == reg.digest
    assert row["delta"] == pytest.approx(0.5)
    assert row["discordant"] == {"baseline_only": 0, "treatment_only": 20}
    assert row["p_mcnemar"] < 0.001 and row["significant"] and row["meets_min_effect"]


def test_a_registration_made_after_the_runs_is_refused(registration_file):
    rows = hcb.build_items(hcb.OPEN, sizes={"math": 10}, domains=("math",))
    base, treat = _two_runs(rows, treatment_better=True)
    late = hcb.preregister(
        hypothesis="x",
        metric="accuracy",
        domains=["math"],
        min_effect=0.1,
        baseline_label="B0",
        treatment_label="T1",
        items=rows,
    )
    with pytest.raises(hcb.ComparisonRefused, match="registered after"):
        hcb.compare(base, treat, late)


def test_reports_over_different_items_are_not_compared(registration_file):
    rows = hcb.build_items(hcb.OPEN, sizes={"math": 10}, domains=("math",))
    other = hcb.build_items(hcb.OPEN, seed="7", sizes={"math": 10}, domains=("math",))
    reg = hcb.preregister(
        hypothesis="x",
        metric="accuracy",
        domains=["math"],
        min_effect=0.1,
        baseline_label="B0",
        treatment_label="T1",
        items=rows,
    )
    base = hcb.run_benchmark(_oracle(rows), rows, label="B0")
    treat = hcb.run_benchmark(_oracle(other), other, label="T1")
    with pytest.raises(hcb.ComparisonRefused, match="item_set_digest"):
        hcb.compare(base, treat, reg)


def test_an_incomplete_run_is_not_compared(registration_file):
    rows = hcb.build_items(hcb.OPEN, sizes={"math": 6}, domains=("math",))
    reg = hcb.preregister(
        hypothesis="x",
        metric="accuracy",
        domains=["math"],
        min_effect=0.1,
        baseline_label="B0",
        treatment_label="T1",
        items=rows,
    )
    base = hcb.run_benchmark(_oracle(rows), rows, label="B0")

    def down(prompt):
        raise ConnectionError("down")

    treat = hcb.run_benchmark(down, rows, label="T1")
    with pytest.raises(hcb.ComparisonRefused, match="incomplete"):
        hcb.compare(base, treat, reg)


# ── the gateway answerer uses the eval lane ─────────────────────────────────


def test_the_gateway_answerer_asks_as_the_eval_runner_inside_the_lane(monkeypatch):
    from ai.gateway import budget
    from ai.gateway.chain import ChainLeg

    seen = []

    class _Client:
        def call_sync(self, request, *, operator):
            seen.append((operator, request.role, budget.eval_lane_active(operator)))

            class _R:
                text = "2"
                cost_usd = 0.0

            return _R()

    monkeypatch.setenv(budget.EVAL_LANE_ENV_CALLS_PER_WINDOW, "10")
    monkeypatch.setenv(budget.EVAL_LANE_ENV_MONTHLY_USD, "1")
    monkeypatch.setenv(budget.EVAL_LANE_ENV_CALLS_PER_MONTH, "10")
    monkeypatch.setattr("ai.gateway.chain.resolve_chain", lambda role: (ChainLeg("ollama", "llama3"),))
    ask = hcb.gateway_answerer(client=_Client())
    assert ask.off_host is False
    assert ask("Compute 1+1").text == "2"
    assert seen == [("eval-runner", "fast", True)]


def test_a_hosted_leg_marks_the_gateway_answerer_off_host(monkeypatch):
    from ai.gateway.chain import ChainLeg

    monkeypatch.setattr(
        "ai.gateway.chain.resolve_chain",
        lambda role: (ChainLeg("ollama", "llama3"), ChainLeg("anthropic", "claude-sonnet-5")),
    )
    assert hcb.gateway_answerer(client=object()).off_host is True

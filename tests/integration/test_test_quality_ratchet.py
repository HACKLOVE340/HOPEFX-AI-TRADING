"""A test-quality register that cannot rot: ceilings, a clean list, and no stale artifact.

Three failure modes this file exists to prevent, each of which actually occurred while building the
truthfulness programme:

1. **A register nobody enforces becomes a description of yesterday.** The counts in
   `artifacts/test_quality_audit.json` are pinned here as *ceilings*: the pile may shrink, never
   grow. Pinning the current number rather than zero is deliberate — the 1.49k weak assertions left cannot be
   fixed in one change, and a red gate that cannot be satisfied gets ignored, which is worse than a
   ceiling that can be lowered.
2. **New tests written to a green dashboard.** Every test file this programme added is in
   `MUST_STAY_CLEAN` and may carry **no** weak finding of any class. The list is one-way: a file may
   be added, and removing one to silence a failure is the exact move this gate exists to catch.
3. **A refusal test that accepts a refusal.** `RANGE-OK-5XX` is the class most specific to this
   platform: `assert r.status_code in (200, 503)` is how a test passes when the route is broken, and
   the repair was to make 503 the *expected* answer with a reason attached. A suite about truthfulness
   must not itself accept a lie.

It also re-runs the auditor against the current tree and fails if the artifact disagrees, so the
register cannot be quietly stale while looking authoritative — the failure mode that bit this
programme twice with the route sweep artifact.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "audit_test_quality.py"
ARTIFACT = REPO / "artifacts" / "test_quality_audit.json"


def _load(name: str = "hopefx_audit_test_quality"):
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # Must be registered in sys.modules before exec: the @dataclass on Finding resolves the module
    # out of sys.modules and raises `AttributeError: 'NoneType' has no __dict__` otherwise.
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


audit = _load()

#: Files this programme wrote or repaired. None may contain a weak assertion.
MUST_STAY_CLEAN = [
    "tests/integration/test_read_routes_refuse_instead_of_reporting_none.py",
    "tests/integration/test_route_truthfulness_ratchet.py",
    "tests/integration/test_test_quality_ratchet.py",  # this file is held to its own standard
    "tests/integration/test_p0_weak_routes_and_three_lies.py",
    "tests/integration/test_declared_route_paths_for_money_and_halt.py",
    "tests/integration/test_money_records_refuse_unstored_writes.py",
    "tests/integration/test_sub_account_transfer_durability.py",
    "tests/integration/test_affiliate_payout_truthfulness.py",
    "tests/integration/test_p0_read_routes_and_an_upload.py",
    "tests/integration/test_money_and_access_boundaries.py",
    "tests/unit/test_nuclear_controls_report_the_venue_not_the_flag.py",
    "tests/unit/test_second_factor_claim_is_not_a_policy_answer.py",
    "tests/unit/test_a_refreshed_token_keeps_its_second_factor_claim.py",
    "tests/unit/test_a_superadmin_control_without_a_store_does_not_claim_success.py",
    "tests/unit/test_a_lost_second_factor_can_be_cleared.py",
    "tests/unit/test_token_revocation_survives_redis.py",
    "tests/unit/test_money_columns_are_exact.py",
    # The three files the weak-test register put at the front of the queue (66 / 40 / 38 weak findings
    # respectively), rewritten on 2026-11-19 and audited to zero. `test_api_routing.py` is the load-
    # bearing one: its 76 tests were all `assert r.status_code in (200, 503, 500)`, which is a pass for
    # a route that raises, so the file meant to prove the HTTP surface worked could not see it break.
    # Each is listed here so the next change to it is held to the standard it now meets.
    "tests/integration/test_api_routing.py",
    "tests/unit/test_signal_engine_status_report.py",
    "tests/unit/test_market_data_modules.py",
    # Written alongside the three product defects the register held OPEN (marketplace purchase record,
    # superadmin risk override, the `?? 0` in the affiliate page). Each is a round trip, not a mock
    # conversation: the purchase test drives buy → read → cancel through one store double, and the
    # override test refuses / allows / refuses again across three store states, which is the sequence
    # the finding was stated as. Both were run against the pre-fix tree first, and the shapes the fix
    # owns fail there (7 of 10, and 2 of 6 on the frontend) while the controls pass either way.
    "tests/integration/test_marketplace_purchase_is_recorded.py",
    "tests/unit/test_superadmin_risk_override_is_enforced.py",
]

#: Ceilings, not targets. Lower them as the register is worked down; never raise one to make a
#: failure go away. Each is a count of *assertions*, so lowering one means real work happened.
#: Measured on 2026-11-19 with `scripts/audit_test_quality.py --write artifacts/test_quality_audit.json`
#: — each ceiling is that measurement, so the first new weak assertion of the class is a failure.
#:
#: NO-PRODUCTION has been corrected three times rather than re-pinned upward. It was 432 before the auditor
#: learned that a test which launches `scripts/foo.py` in a subprocess, or loads it with
#: `spec_from_file_location`, does execute production code — 67 findings, all in ratchet-style
#: meta-tests. It is 171 now because the *other* half of the rule was wrong: "imports no repository
#: package" was tested against a hardcoded list of 20 names in a repository with 59 importable top-level
#: packages, so `tests/unit/test_market_data_modules.py` — which imports `market_data.*` in every test
#: body — was reported as exercising no production code, with `market_data` printed inside the finding's
#: own snippet as the contradiction. `scripts/audit_test_quality.py::_product_roots` now derives the set
#: from the tree, which released 194 false positives. Correcting the rule is what a register is for;
#: inflating the ceiling would have been the alternative, and deleting the finding from the file would
#: have been worse. The third correction (2026-12-06, 191 -> 94) is described at its entry below: an
#: imported `scripts.*` module or root-level product module now counts as the launched one already did.
CEILINGS = {
    # Each of these moved UP on 2026-11-19 by exactly the number of findings a blind spot in the
    # instrument had never reported — see the `parametrize` correction below. That is the one
    # legitimate reason a ceiling rises here, and it comes with an obligation: the newly visible
    # findings are now somebody's queue, so `docs/audit/CORRECTION_REGISTER.md` carries them as
    # PARAMETRISED-WEAK-TESTS-BECAME-VISIBLE rather than leaving them as an unexplained number.
    #
    # 2026-11-28, +47 net across five kinds: the merge of `origin/claude/brave-hamilton-f9ih9s`
    # (36d87ebb0) grew the audited base from 1,813 test modules to 2,015 and appended tests to
    # several files that were already measured. The gross movement is 222 findings added and 175
    # removed — the auditor re-read every file, and some files got cleaner while 69 others got
    # weaker-looking, mostly because nobody had ever counted them here. So the rise is the base
    # changing rather than this lineage's tests rotting, but it is NOT a repair, and it is not free:
    # `TRUNK-TEST-FILES-INHERITED-OUTSIDE-THE-QUALITY-RATCHET` in `docs/ai/MASTER_OUTSTANDING.md`
    # carries the per-file queue, largest first, and each ceiling goes back down as a line of it is
    # fixed. The sixth kind, RANGE-OK-5XX, did NOT move: its +1 came from
    # `tests/integration/test_p0_weak_routes_and_three_lies.py`, which this merge repaired instead
    # (a `== 504` assertion and the `(502, 504)` range it replaced had both survived the union; the
    # range was deleted, which is why the ceiling is still 49).
    # 2026-12-13 (all five below): lowered to the measured count. VACUOUS 826 -> 583 is the auditor
    # learning to see `<mock>.assert_*()` / `self.assertX()` calls and same-class `self._helper()`
    # methods that assert (243 false positives; 76 of them had been listed as VACUOUS *and* MOCK-ONLY).
    # The rest is test work: 264 findings in 34 risk, kill-switch, execution, broker, auth and route
    # files strengthened, each shown to fail against a deliberate break, and 7 skipped tests run.
    "VACUOUS": 474,
    # 2026-12-06, 191 -> 94: an instrument correction, not test work (owner decision "count scripts as
    # code, record waiver"). The auditor counted `scripts/foo.py` launched by path as repository code
    # but reported `from scripts import foo` as reaching none, and read root modules (`kill_switch.py`,
    # `app.py`, `ollama_server.py`) not at all. Set from the BASELINE population, never the branch: the
    # new rule run over `git archive 63c0e2aef` (the commit that pinned 191, 2,015 test modules) gives
    # 94. The branch measures 98 under the same rule; the 4 above the ceiling are pure repository-config
    # guards waived by the owner in `NO_PRODUCTION_WAIVERS` below, which subtracts from this kind only.
    "NO-PRODUCTION": 94,
    "MOCK-ONLY": 242,  # 295 -> 337 (assert_not_awaited now recognised) -> 242 after the repairs
    "TAUTOLOGY": 92,
    "RANGE-OK-5XX": 34,
    "RANGE-OK-4XX": 77,
}

#: What moved each number, so a lowering is attributable and can be challenged:
#:   VACUOUS 890 → 805, MOCK-ONLY 297 → 276, TAUTOLOGY 94 → 93.
#:     144 findings were in the three files listed above (66 + 40 + 38), replaced with assertions on
#:     measured status codes, response bodies and recorder state. The remainder is the auditor's new
#:     `_asserting_helpers` rule: a test that delegates its checks to a same-module helper containing a
#:     real `assert` is not vacuous, and 30 findings across the suite were that shape. The rule ships
#:     with a two-sided control in `run_negative_controls()` — a helper with no assertion still flags its
#:     caller, and a blanket exemption fails the other control — so widening it is not free.
#:   RANGE-OK-5XX 81 → 45, RANGE-OK-4XX 128 → 99: the 66 range assertions in `test_api_routing.py`,
#:     each replaced by an exact status plus the reason a refusal gave.
#:   NO-PRODUCTION 365 → 171: not test work at all — the rule correction described above.
#:   2026-11-19, every kind above +3..+12: also not test work. `NON_TEST_DECORATORS` listed
#:   `parametrize`, and `_is_test` used it to skip the function — so 1,047 parametrised test bodies
#:   (3.2% of the suite, 35 weak findings) were outside every rule and outside `test_functions`,
#:   which this file publishes as "how many bodies the auditor read". Removing the entry is the fix;
#:   the ceilings moved to the corrected measurement rather than the findings being quietly waived,
#:   and the auditor now ships a two-sided control so the exclusion cannot come back: a parametrised
#:   vacuous test must still be flagged, and a `@pytest.fixture` named `test_config` must still not be.
#: Total weak findings 1,855 → 1,489. In the three rewritten files that is 143 findings removed and 2
#: net new tests (the websocket handshake split in two, and the measured full-execution path added to
#: `test_signal_engine_status_report.py`); the other 223 came from the asserting-helper rule, which
#: forgives a test that delegates to a helper that genuinely asserts.
#:
#: The committed artifact measures 33,123 test functions across 1,809 modules — 32,074 read by the
#: auditor before it stopped treating `@pytest.mark.parametrize` as a reason not to look inside, plus
#: the 1,047 bodies that exclusion hid. Two more arrived afterwards from `test_ci_workflow_parity.py`,
#: and the arithmetic held for the first time in this file's recent history — +2 added, +2 measured,
#: because parametrised tests are now inside the denominator that counts them. The two files written
#: against the open product defects add 34 of them (10 + 24 functions, collecting 44 cases because
#: the override file parametrises its store states and its two `check_modify_order` bodies) and no
#: finding, which is why no ceiling moved when they landed: a new file can only lower a ceiling, and
#: if adding tests ever *raises* one, the new file is the thing to fix — not the ceiling. The override file's later functions are the ones
#: that matter to this ratchet's honesty: the pair pinning `check_modify_order` to the same ceiling
#: `size_order` uses is a behaviour change in its own right (a deployment configuring 10 % was
#: limited to 5 % on open and to 10 % on modify), and the four asserting the provider seam exist
#: because `risk -> cache` is not an allowed import edge — so the enforcement is wired at the two
#: process owners and asserted by syntax tree, not by a grep that a comment would satisfy.
#:
#: Count this number as a total of examined bodies, and note it moves whenever anyone writes a test:
#: it was 32,042, 32,065, 32,066, 32,072, 32,074 inside one working day — each step a real addition
#: or an instrument correction rather than a re-pin, and each one caught by re-running the auditor
#: last instead of trusting the note. (My own four new tests moved it by only 2, not 4, which is how
#: the `parametrize` blind spot announced itself: two of the four were parametrised and therefore
#: invisible to the counter that was supposed to count them.) The gate below compares the
#: artifact against `CEILINGS`, never against this sentence — a comment cannot fail a build, which is
#: why the ceiling table exists beside it.

#: A finding on the clean list that a human read, in place, and judged correct as written. Each one
#: names the class and the reason — the same discipline as `ALREADY_HONEST` in the route sweep, where
#: an exemption without a paragraph attached is just a suppression with better manners. The staleness
#: test below deletes a waiver whose finding has gone away, so fixing the underlying test cannot
#: leave a stale allowance behind.
CLEAN_LIST_WAIVERS = {
    "tests/integration/test_declared_route_paths_for_money_and_halt.py": {
        "RANGE-OK-4XX": "the workspace-gate case is the same shape — an unauthenticated write must be "
        "refused by the real `_superadmin` dependency, and both 401 and 403 are refusals",
    },
    "tests/integration/test_p0_read_routes_and_an_upload.py": {
        "RANGE-OK-4XX": "the traversal case documents that the *router* normalises the path, so 404 "
        "and 200 are both possible outcomes of the request itself; the assertion that carries the "
        "weight is inside `if res.status_code == 200`, which fails if the handler wrote outside its "
        "own directory",
    },
}


#: The ONE kind a waiver may apply to, and the only place waivers are kept.
WAIVED_KIND = "NO-PRODUCTION"

#: Owner-approved waivers for test files with no product code to call — pure repository-configuration
#: guards (a workflow file, a lock, the Dockerfile, test ordering). Decided by the owner on 2026-12-06
#: ("count scripts as code, record waiver"). Rules, each enforced by a test below:
#:   * a waiver removes that file's finding from the NO-PRODUCTION count only; every other kind found in
#:     the file still counts against its ceiling;
#:   * a waiver whose file is gone, or is no longer NO-PRODUCTION, fails the ratchet and must be deleted;
#:   * the list is a literal here and nowhere else, so it cannot grow without an edit to this file, and
#:     every entry carries a reason, `approved_by: owner` and the decision date.
#: A test that CAN call product code is repaired, not waived: `test_hdwallet_uses_coincurve_not_ecdsa.py`
#: was on the candidate list and now asserts that `payments/crypto/address_generator.py` derives
#: through the hdwallet it guards.
NO_PRODUCTION_WAIVERS: dict[str, dict[str, str]] = {
    "tests/unit/test_ci_lock_carries_published_security_fixes.py": {
        "reason": "reads pins and environment markers from requirements*.txt and the CI/production locks; "
        "the files under test are dependency declarations, and no product module parses them",
        "approved_by": "owner",
        "date": "2026-12-06",
    },
    "tests/unit/test_frontend_build_ci_job.py": {
        "reason": "pins the contract of the `frontend-build` job in .github/workflows/ci.yml against the "
        "Dockerfile; the subject is a workflow file, which no Python module reads or runs",
        "approved_by": "owner",
        "date": "2026-12-06",
    },
    "tests/unit/test_image_installs_the_audited_lock.py": {
        "reason": "pins the Dockerfile's install of requirements.lock and its GPU-wheel filter pattern; "
        "the subject is the image build file, which no Python module reads",
        "approved_by": "owner",
        "date": "2026-12-06",
    },
    "tests/unit/test_order_contamination_pairs.py": {
        "reason": "runs polluter/victim test pairs in a fresh pytest subprocess; it reaches product code "
        "only transitively through those test files, and has no product function of its own to call",
        "approved_by": "owner",
        "date": "2026-12-06",
    },
}


def _apply_waivers(findings: list, waivers: dict[str, dict[str, str]] = NO_PRODUCTION_WAIVERS) -> list:
    """Drop a waived file's finding of `WAIVED_KIND` only; every other finding is kept."""
    return [f for f in findings if not (f.kind == WAIVED_KIND and f.file in waivers)]


def _stale_waivers(waivers: dict[str, dict[str, str]], repo: Path = REPO) -> list[str]:
    """Waivers that no longer describe a finding: the file is gone, or it is not NO-PRODUCTION any more."""
    stale: list[str] = []
    for rel in sorted(waivers):
        path = repo / rel
        if not path.is_file():
            stale.append(f"{rel}: file no longer exists")
        elif not any(f.kind == WAIVED_KIND for f in audit.audit_source(rel, path.read_text(encoding="utf-8"))):
            stale.append(f"{rel}: no longer {WAIVED_KIND}")
    return stale


#: A full scan of ``tests/`` (about 2,300 files) takes ~26 s on a quiet 4-core host and passed
#: 120 s once on a loaded hosted runner (3.12 shard 6, 2026-12-14), where pytest-timeout charges the
#: module fixture's scan to the first test that uses it. The budget is for that whole-tree scan;
#: no assertion changes.
FULL_SCAN_TIMEOUT = 600


@pytest.fixture(scope="module")
def counts() -> dict[str, int]:
    findings = _apply_waivers(audit.scan(audit._test_paths(REPO / "tests")))
    tally: dict[str, int] = {}
    for f in findings:
        tally[f.kind] = tally.get(f.kind, 0) + 1
    return {k: tally.get(k, 0) for k in CEILINGS}


def _finding(kind: str, file: str):
    return audit.Finding(kind, file, 1, "t", "s", "n")


def test_a_waiver_removes_only_its_own_kind():
    waivers = {"tests/unit/test_cfg.py": {"reason": "x", "approved_by": "owner", "date": "2026-12-06"}}
    findings = [
        _finding("NO-PRODUCTION", "tests/unit/test_cfg.py"),
        _finding("VACUOUS", "tests/unit/test_cfg.py"),
        _finding("NO-PRODUCTION", "tests/unit/test_other.py"),
    ]
    kept = sorted((f.kind, f.file) for f in _apply_waivers(findings, waivers))
    assert kept == [("NO-PRODUCTION", "tests/unit/test_other.py"), ("VACUOUS", "tests/unit/test_cfg.py")]


def test_a_stale_waiver_is_reported(tmp_path: Path):
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_cfg.py").write_text("def test_x():\n    assert 'a'.upper() == 'A'\n", encoding="utf-8")
    (tests_dir / "test_fixed.py").write_text(
        "from scripts import ruff_ratchet\n\n\ndef test_x():\n    assert ruff_ratchet.main\n", encoding="utf-8"
    )
    entry = {"reason": "x", "approved_by": "owner", "date": "2026-12-06"}
    waivers = {"tests/test_cfg.py": entry, "tests/test_fixed.py": entry, "tests/test_gone.py": entry}
    assert _stale_waivers(waivers, tmp_path) == [
        "tests/test_fixed.py: no longer NO-PRODUCTION",
        "tests/test_gone.py: file no longer exists",
    ]


def test_every_waiver_is_still_earning_its_place():
    stale = _stale_waivers(NO_PRODUCTION_WAIVERS)
    assert not stale, f"delete these waivers: {stale}"


def test_waivers_are_a_reviewed_literal_in_this_file():
    """The list can only change by editing this file, and every entry is an owner decision with a reason."""
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    literal = None
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == "NO_PRODUCTION_WAIVERS":
            literal = ast.literal_eval(node.value)
    assert literal == NO_PRODUCTION_WAIVERS, "NO_PRODUCTION_WAIVERS must be a literal, not built at runtime"
    for rel, entry in NO_PRODUCTION_WAIVERS.items():
        assert rel.startswith("tests/") and rel.endswith(".py"), rel
        assert set(entry) == {"reason", "approved_by", "date"}, (rel, sorted(entry))
        assert entry["approved_by"] == "owner" and entry["date"] == "2026-12-06", (rel, entry)
        assert len(entry["reason"]) > 40, f"{rel}: a waiver needs a real reason"


def test_the_auditor_catches_each_class_it_claims():
    """Every rule is proved against a snippet written to trip it.

    An auditor that silently finds nothing is worse than none: the register reads as a clean bill of
    health. A renamed finding class or a moved AST node blinds a rule, and this is what notices —
    the same check that exposed the dict-literal blind spot in the route sweep, which had hidden a
    zero-fill for two passes.
    """
    missing = audit.run_seeds()
    assert not missing, (
        f"these rules are registered but find nothing on their own fixture: {missing} — the register "
        "under-reports; fix the detector rather than deleting the seed"
    )


def test_every_exemption_control_holds_in_both_directions():
    """`run_negative_controls()` was reachable only through `--self-test`; run it here too."""
    wrong = audit.run_negative_controls()
    assert wrong == [], f"an exemption forgives too much or too little: {wrong}"


@pytest.mark.timeout(FULL_SCAN_TIMEOUT)
def test_every_ceiling_is_held(counts: dict[str, int]):
    over = {k: (counts.get(k, 0), cap) for k, cap in CEILINGS.items() if counts.get(k, 0) > cap}
    assert not over, "weak-assertion ceilings exceeded: " + "; ".join(
        f"{k}: {have} found, ceiling {cap} — repair the tests, do not raise the number"
        for k, (have, cap) in over.items()
    )


def test_the_honest_suites_do_not_accept_a_refusal_as_a_success():
    """Suites on the clean list must never accept a 5XX as a passing status.

    They assert the refusal *and its reason*, which is a different claim from "some status in a
    range". If one starts carrying `in (200, 503)`, the contract was weakened to make a test green.
    """
    findings = audit.scan([REPO / rel for rel in MUST_STAY_CLEAN])
    guarded = sorted({f.file for f in findings if f.kind == "RANGE-OK-5XX"})
    assert not guarded, f"{guarded} accept a 5XX status as a pass; assert the refusal instead"


@pytest.mark.parametrize("rel", MUST_STAY_CLEAN)
def test_files_written_by_this_programme_stay_clean(rel: str):
    path = REPO / rel
    # Existence is a precondition, reported rather than asserted: `assert path.exists()` is itself
    # the shape this auditor calls TAUTOLOGY, and a file on this list proving only that it exists is
    # precisely the vacuous test the register is for.
    if not path.is_file():
        pytest.fail(f"{rel} is on the clean list and must exist; the list cannot cite a phantom")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    declared = _test_names(tree)
    assert declared, f"{rel} exists but declares no test functions, so it runs no code"
    waivers = CLEAN_LIST_WAIVERS.get(rel, {})
    findings = [f for f in audit.scan([path]) if _owner_of(tree, f.line) and f.kind not in waivers]
    own = findings
    assert not own, f"{rel} regressed — weak assertion(s) in {len(declared)} real test(s): " + "; ".join(
        f"{f.kind}:{f.line} {f.test} ({f.note})" for f in own[:6]
    )


def test_a_waiver_must_still_be_earning_its_place():
    """The mirror of the route sweep's staleness rule: an exemption that no longer describes a real
    finding is deleted, not inherited.

    Without this, a waiver outlives the fix it excused and the clean list quietly stops meaning
    "clean" — which is how suppression lists grow in every codebase that has ever had one.
    """
    for rel, by_kind in CLEAN_LIST_WAIVERS.items():
        assert rel in MUST_STAY_CLEAN, f"{rel} has a waiver but is not on the clean list"
        path = REPO / rel
        tree = ast.parse(path.read_text(encoding="utf-8"))
        present = {f.kind for f in audit.scan([path]) if _owner_of(tree, f.line)}
        stale = sorted(k for k in by_kind if k not in present)
        assert not stale, f"{rel}: waiver(s) {stale} no longer describe a finding — remove them"
        for kind, reason in by_kind.items():
            assert len(reason) > 40, f"{rel}/{kind}: a waiver needs a real reason, not a shrug"


#: Snippets for the release rule that corrected NO-PRODUCTION, kept as module constants so the
#: quoting stays readable and a future reader can paste them into a file to check the behaviour.
_SNIPPET_SUBPROCESS = """SCRIPT = ROOT / "scripts" / "tool.py"
import subprocess


def test_cli_refuses_without_a_key():
    proc = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True)
    assert proc.returncode == 1
"""

_SNIPPET_LOADER = """import importlib.util

SCRIPT = REPO / "scripts" / "audit_me.py"


def test_the_rule_catches_its_fixture():
    spec = importlib.util.spec_from_file_location("audited", SCRIPT)
    assert spec and spec.name
"""

_SNIPPET_STDLIB_ONLY = """def test_string_helper_is_lowercase():
    assert "AbC".lower() == "abc"
"""


def _kinds(src: str) -> set[str]:
    return {f.kind for f in audit.audit_source("seed.py", src)}


def test_the_auditor_releases_a_test_that_launches_source_by_path():
    """The rule that lowered NO-PRODUCTION from 432 to 365, proved rather than asserted in prose.

    A subprocess CLI run and a `spec_from_file_location` load are the two shapes this repository's
    meta-tests use to execute the thing they audit. The auditor must not report those as tests that
    touch no production code — and must still report a file that only exercises the stdlib, so the
    release rule cannot quietly become a blanket pardon.
    """
    assert "NO-PRODUCTION" not in _kinds(_SNIPPET_SUBPROCESS), "a subprocess CLI test was still reported"
    assert "NO-PRODUCTION" not in _kinds(_SNIPPET_LOADER), "a path-loaded module test was still reported"
    assert "NO-PRODUCTION" in _kinds(_SNIPPET_STDLIB_ONLY), (
        "a stdlib-only test stopped being reported: the rule now forgives the case it exists for"
    )


#: Owner decision 2026-12-06 ("count scripts as code, record waiver"): importing repository tooling is
#: reaching repository code exactly as launching it by path already was. Each form below must be
#: released; each control beside it must still be reported, so the release cannot become a pardon.
_SNIPPET_FROM_SCRIPTS = """from scripts import ruff_ratchet as rr


def test_the_ratchet_counts():
    assert rr is not None
"""

_SNIPPET_IMPORT_SCRIPTS_DOTTED = """import scripts.ruff_ratchet


def test_the_ratchet_counts():
    assert scripts.ruff_ratchet is not None
"""

_SNIPPET_FROM_SCRIPTS_MODULE = """from scripts.ruff_ratchet import main


def test_the_ratchet_counts():
    assert main is not None
"""

_SNIPPET_SYS_PATH_SCRIPT = """import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import audit_test_quality as auditor


def test_the_auditor_loads():
    assert auditor is not None
"""

_SNIPPET_ROOT_MODULE = """import app


def test_the_app_module_loads():
    assert app is not None
"""

#: Controls: the sys.path form releases only a name that IS a script; a stdlib import after the same
#: insert, a name that is not a file under scripts/, the test suite's own conftest, a scripts-named import
#: WITHOUT the sys.path insert (a bare `import audit_test_quality` cannot resolve), and a RELATIVE import
#: spelled like a root module (`from .app import x` names a tests-local file) all stay reported.
_SNIPPET_SYS_PATH_STDLIB = """import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "scripts"))

import json


def test_json_round_trips():
    assert json.loads("1") == 1
"""

_SNIPPET_SYS_PATH_NOT_A_SCRIPT = """import sys

sys.path.insert(0, "scripts")

import no_such_script_module_xyz


def test_nothing_real():
    assert no_such_script_module_xyz is not None
"""

_SNIPPET_SCRIPT_NAME_WITHOUT_PATH = """import audit_test_quality


def test_unreachable_name():
    assert audit_test_quality is not None
"""

_SNIPPET_RELATIVE_ROOT_NAME = """from .app import helper


def test_local_helper():
    assert helper() == 1
"""

_SNIPPET_CONFTEST_ONLY = """import conftest


def test_fixture_module():
    assert conftest is not None
"""


@pytest.mark.parametrize(
    "src",
    [
        _SNIPPET_FROM_SCRIPTS,
        _SNIPPET_IMPORT_SCRIPTS_DOTTED,
        _SNIPPET_FROM_SCRIPTS_MODULE,
        _SNIPPET_SYS_PATH_SCRIPT,
        _SNIPPET_ROOT_MODULE,
    ],
    ids=["from-scripts", "import-scripts-dotted", "from-scripts-module", "sys-path-script", "root-module"],
)
def test_the_auditor_counts_an_imported_repository_module_as_production(src: str):
    kinds = _kinds(src)
    assert "NO-PRODUCTION" not in kinds, f"an import of repository code was still reported: {sorted(kinds)}"


@pytest.mark.parametrize(
    "src",
    [
        _SNIPPET_SYS_PATH_STDLIB,
        _SNIPPET_SYS_PATH_NOT_A_SCRIPT,
        _SNIPPET_SCRIPT_NAME_WITHOUT_PATH,
        _SNIPPET_CONFTEST_ONLY,
        _SNIPPET_RELATIVE_ROOT_NAME,
        _SNIPPET_STDLIB_ONLY,
    ],
    ids=[
        "sys-path-then-stdlib",
        "sys-path-then-unknown",
        "script-name-no-path",
        "conftest",
        "relative-root-name",
        "stdlib-only",
    ],
)
def test_the_auditor_still_reports_a_test_that_reaches_no_repository_code(src: str):
    kinds = _kinds(src)
    assert "NO-PRODUCTION" in kinds, f"a test reaching no repository code was released: {sorted(kinds)}"


def _test_names(tree: ast.AST) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            out.add(node.name)
    return out


def _owner_of(tree: ast.AST, line: int) -> bool:
    """Is `line` inside a test function, as opposed to at module scope?

    Scoping the gate to findings inside a test body keeps the rule about what the register claims to
    measure. A module-level finding — an import, a constant — would otherwise fail a file for style,
    and style failures on a quality gate teach people to ignore the gate.
    """
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or not node.name.startswith("test_"):
            continue
        if node.lineno <= line <= (node.end_lineno or node.lineno):
            return True
    return False


@pytest.mark.timeout(FULL_SCAN_TIMEOUT)
def test_the_artifact_is_not_stale():
    """`docs/assurance/WEAK_TEST_REGISTER.md` cites this artifact; a stale one misleads loudly.

    Regenerating in-process costs a couple of seconds and catches the failure mode of "the code
    moved, the artifact did not". Skipped rather than failed when the artifact is absent: it is a
    generated file, and a fresh clone legitimately has none.
    """
    if not ARTIFACT.exists():
        pytest.skip("artifacts/test_quality_audit.json is generated, not committed")
    recorded = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    paths = audit._test_paths(REPO / "tests")
    assert recorded["audited_files"] == len(paths), (
        f"the register audited {recorded['audited_files']} files, the tree has {len(paths)} — rerun "
        "`scripts/audit_test_quality.py --write artifacts/test_quality_audit.json`"
    )
    live: dict[str, int] = {}
    for f in audit.scan(paths):
        live[f.kind] = live.get(f.kind, 0) + 1
    drift = {k: (recorded["counts"].get(k, 0), v) for k, v in live.items() if recorded["counts"].get(k, 0) != v}
    assert not drift, (
        f"the register disagrees with the code ({drift}) — regenerate it in the same commit as the change, "
        "never in a follow-up that nobody reads"
    )


@pytest.mark.timeout(FULL_SCAN_TIMEOUT)
def test_the_auditor_runs_as_a_command():
    """The generator must work from the shell, not only in-process: that is how it gets refreshed."""
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--worst", "1"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
        timeout=900,
    )
    # Exit 1 is the auditor reporting that weak findings exist, not a crash; both are acceptable
    # here. An unhandled traceback, or exit 2 from argparse, is not.
    assert proc.returncode in (0, 1), f"unexpected exit {proc.returncode}: {proc.stderr[-400:]}"
    assert "Traceback" not in proc.stderr, proc.stderr[-600:]
    assert "test modules audited" in proc.stdout, proc.stdout[-300:]

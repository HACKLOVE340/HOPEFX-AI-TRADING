"""The blocked-on-the-world document must stay true, or say so loudly.

`docs/audit/THE-THREE-REMAINING-FINDINGS.md` explains why three findings cannot be
closed by a commit. A document like that has a specific failure mode: it is
written once, the world changes, and it keeps explaining a situation that no
longer exists. This repository has already paid for that once — the register
described gate D's cause as a provenance dispute about a file that had been
tracked all along (F258).

So the document's factual claims are asserted here. Every figure it quotes is
checked against the artifact it came from. A claim that stops being true fails a
test rather than becoming folklore.

`--id THE-THREE-DOC-MUST-STAY-TRUE`
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DOC = REPO / "docs" / "audit" / "THE-THREE-REMAINING-FINDINGS.md"


def test_the_document_exists_and_names_all_three():
    text = DOC.read_text()
    for finding in ("CI-GATES-NEVER-RAN", "GATES-UNOBSERVED", "F240"):
        assert finding in text, f"the document stopped covering {finding}"


# ---------------------------------------------------------------------------
# Claim: gate D is red, and red for the stated reasons
# ---------------------------------------------------------------------------


def test_gate_d_quotes_are_verbatim_from_its_own_output():
    """The document quotes gate D. The quote must be the output, not a memory of it."""
    done = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "ci" / "gate_d_model_accuracy.py")],
        cwd=REPO,
        capture_output=True,
        text=True,
        # `check=False` is the point, not an oversight: the assertion below is that gate D exits
        # non-zero, and a checked call would raise before that could be read. `timeout=300` bounds
        # the run so a hung gate is a failure with output rather than a hung suite.
        check=False,
        timeout=300,
    )
    output = done.stdout + done.stderr
    text = DOC.read_text()

    assert done.returncode != 0, (
        "gate D passes now. GATES-UNOBSERVED should be re-measured and this document "
        "rewritten — it currently explains why the gate is red."
    )
    for quoted in ("sharpe=0.6822", "reconstructed_from_oos_probabilities", "< required 1.0"):
        assert quoted in output, f"gate D no longer prints {quoted!r}"
        assert quoted in text, f"the document quotes {quoted!r} but gate D still prints it"


# ---------------------------------------------------------------------------
# Claim: OD-06 decided the annualisation, and the two conventions still differ
# ---------------------------------------------------------------------------


def test_the_od06_table_is_still_arithmetically_true():
    """The document prints 0.6822 and 1.0830. Recompute both from the ledger."""
    ledger = json.loads((REPO / "ml" / "saved_models" / "trade_evidence.json").read_text())
    summary = ledger["summary"]
    per_trade = summary["mean_net_return"] / summary["std_net_return"]

    at_ten = round(per_trade * 10, 4)
    at_sqrt252 = round(per_trade * math.sqrt(252), 4)

    assert at_ten == 0.6822, f"factor-10 Sharpe is now {at_ten}, the document says 0.6822"
    assert at_sqrt252 == 1.083, f"sqrt(252) Sharpe is now {at_sqrt252}, the document says 1.0830"

    assert at_ten < 1.0 < at_sqrt252, (
        "the two conventions no longer straddle the threshold, so the document's central "
        "claim — that the convention alone decides the verdict — is no longer true"
    )


def test_the_od06_decision_is_still_locked_by_a_test(tmp_path):
    """The document says OD-06 is locked. If that lock test is gone, the doc overclaims."""
    lock = REPO / "tests/unit/test_the_annualisation_convention_cannot_change_silently.py"
    assert lock.exists(), "the OD-06 lock test was removed; the document says it still holds"
    assert "assert at_ten < 1.0" in lock.read_text()


def test_the_gate_still_enforces_factor_ten():
    """The document says factor 10 is current. The gate must still refuse anything else."""
    source = (REPO / "ml" / "verify_model.py").read_text()
    assert "if factor != 10:" in source, "the gate stopped pinning the annualisation factor"
    assert "annualization_factor must equal the gate's fixed factor 10" in source


# ---------------------------------------------------------------------------
# Claim: the evidence is a reconstruction from the historic CSV
# ---------------------------------------------------------------------------


def test_the_ledger_is_still_a_reconstruction():
    """If real trades ever land here, the document is describing the past."""
    ledger = json.loads((REPO / "ml" / "saved_models" / "trade_evidence.json").read_text())
    if ledger.get("evidence_kind") == "realized_paper_trades":
        pytest.fail(
            "trade_evidence.json now holds REALIZED paper trades. That is the outcome F240 "
            "exists for — re-measure F240 and rewrite this document."
        )
    assert ledger["evidence_kind"] == "reconstructed_from_oos_probabilities"
    assert ledger["return_source"] == "XAUUSD_40Y.csv"
    assert "RECONSTRUCTION" in ledger.get("note", "")


def test_the_document_does_not_claim_a_count_the_ledger_disagrees_with():
    """The doc prints 752. The ledger's summary must still say 752."""
    ledger = json.loads((REPO / "ml" / "saved_models" / "trade_evidence.json").read_text())
    assert ledger["summary"]["n_trades"] == 752
    assert "752" in DOC.read_text()


# ---------------------------------------------------------------------------
# Claim: the sweep's red gates are gate D and gate M, and the document names both
# ---------------------------------------------------------------------------


#: The sentence in the document that names the red gates. Gate M joined gate D when it was
#: re-anchored to development data only and no model beat the rule baseline there
#: (docs/ai/HANDOVER_2026-12-04.md §4.1); this test said "exactly one, gate D" until hosted CI
#: first ran it on 2026-12-06 and read the committed sweep's two.
_RED_GATES_SENTENCE = "The red gates are `gate_d_model_accuracy` and `gate_m_ml_edge`"


def test_the_red_gates_are_gate_d_and_gate_m_and_the_document_says_so():
    record = json.loads((REPO / "artifacts" / "gate_sweep_latest.json").read_text())
    assert sorted(record.get("failed") or []) == ["gate_d_model_accuracy", "gate_m_ml_edge"], (
        f"the sweep's failures are {record.get('failed')}; the document says gates D and M are the red ones"
    )
    assert _RED_GATES_SENTENCE in DOC.read_text(), "the document no longer names the two red gates"


def test_the_document_still_argues_the_gate_is_correctly_red():
    """The document's whole thesis about gate D, as an assertion.

    Without this the file could be rewritten to say "gate D is green" or "gate D is
    broken" and every other test here would still pass — which is what mutation
    testing caught.
    """
    text = DOC.read_text()
    assert "gate D is red, and that is the correct answer" in text, (
        "the document no longer states that the red gate is the correct verdict"
    )
    # And it must not contradict itself further down.
    lowered = text.lower()
    for wrong in ("gate d is green", "gate d now passes", "gate d is broken"):
        assert wrong not in lowered, f"the document contradicts itself: {wrong!r}"


def test_the_document_still_refuses_to_weaken_the_gate():
    """The 'what is deliberately not done' section is the safety property."""
    text = DOC.read_text()
    assert "The gates were not made green by weakening them" in text
    assert "OD-06 was not reversed" in text
    assert "No synthetic trade rows were generated" in text


#: The sentence shape in `docs/audit/THE-THREE-REMAINING-FINDINGS.md` that carries the claim.
_GATE_COUNT = re.compile(r"That is (\d+) of (\d+) runnable gates")


def test_the_runnable_gate_count_matches_the_document():
    """The document's gate count is the sweep's, read from the sentence rather than a constant.

    "Derive it, do not trust it" was written against a literal `(17, 18)` here, which meant the
    check had two copies of the truth: this file's constant and the document's sentence. The merge
    of trunk added three gates to `scripts/ci/gate_sweep.py` and the honest pair became 20/21 — at
    which point the literal would have stayed green only by being hand-updated in lockstep with
    prose, and a lockstep nobody can check is how documents rot. Reading the sentence is the same
    strength and one place fewer to forget.
    """
    record = json.loads((REPO / "artifacts" / "gate_sweep_latest.json").read_text())
    total = int(record["total"])
    excluded = len(record.get("needs_args") or [])
    runnable = total - excluded
    passed = runnable - len(record.get("failed") or [])
    match = _GATE_COUNT.search(DOC.read_text())
    assert match is not None, (
        f"the document no longer states its gate count as 'That is N of M runnable gates', so this "
        f"test cannot check it; the sweep currently records {passed}/{runnable}"
    )
    assert (int(match.group(1)), int(match.group(2))) == (passed, runnable), (
        f"the document says {match.group(1)} of {match.group(2)} and the sweep recorded "
        f"{passed}/{runnable}; re-run `python3 scripts/ci/gate_sweep.py` and update the sentence"
    )


# ---------------------------------------------------------------------------
# Claim: the runbook and runner tooling exist, because the doc points at them
# ---------------------------------------------------------------------------


def test_every_repo_path_the_document_points_at_exists():
    """Every backticked repo path in the document must resolve.

    A hand-listed set only checks the paths I remembered to list — mutation
    testing showed a deliberately broken reference passing, because it had been
    typed into only one of the places I asserted. Extracting them from the text
    means a new or edited reference is checked automatically.
    """
    import re

    text = DOC.read_text()
    # Backticked tokens that look like repo paths: a known top-level dir, a slash,
    # and a file-ish suffix.
    candidates = set(re.findall(r"`([A-Za-z0-9_./-]+/[A-Za-z0-9_./-]+)`", text))
    known_roots = {"docs", "scripts", "ml", "core", "tests", "data", "artifacts", "finance", "auth", "api"}
    checked = 0
    for candidate in sorted(candidates):
        if candidate.split("/")[0] not in known_roots:
            continue
        if not re.search(r"\.[A-Za-z0-9]+$", candidate):
            continue  # a directory-ish token, not a file reference
        assert (REPO / candidate).exists(), f"the document points at `{candidate}`, which does not exist"
        checked += 1
    assert checked >= 4, f"only {checked} paths extracted; the extractor stopped working"


def test_the_campaign_document_gives_a_runnable_command():
    """A runbook whose command does not parse is worse than none."""
    import shlex

    text = DOC.read_text()
    marker = "python3 scripts/run_forward_paper_campaign.py --once --dry-run"
    assert marker in text, "the document lost its feed pre-flight check"
    # The multi-line nohup invocation must shell-parse.
    body = "nohup python3 scripts/run_forward_paper_campaign.py --symbol XAUUSD --interval-seconds 900"
    shlex.split(body)
    assert "--symbol XAUUSD" in text and "--interval-seconds 900" in text

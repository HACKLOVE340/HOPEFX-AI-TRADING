# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A test run must not plant fills in the repository's unconfirmed-fill trace.

`finance.fill_posting.unconfirmed_fill_path()` defaults to the cwd-relative
``var/state/unconfirmed_fills.jsonl``, which is the repository file when pytest
runs from the root. Reconciliation (`read_unconfirmed_fills`,
`find_unresolved_fills`) reads every line of that file as a REAL fill the venue
executed and the books did not record. Several suites reach the failure path of
the fill writer, and each one used to append a line there, so running the tests
manufactured discrepancies that an operator would then chase against a venue
statement.

`tests/conftest.py` now sends the trace to a per-test temporary file and fails
any test that still changes the repository's file.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
REAL_TRACE = REPO / "var" / "state" / "unconfirmed_fills.jsonl"


def _fingerprint(path: Path) -> tuple:
    try:
        st = path.stat()
    except FileNotFoundError:
        return (False, 0, 0)
    return (True, st.st_size, st.st_mtime_ns)


class _BrokenSession:
    def query(self, *_a, **_k):
        raise RuntimeError("database unavailable")

    def rollback(self):
        pass

    def close(self):
        pass


def test_the_trace_path_a_test_sees_is_not_the_repository_file():
    from finance.fill_posting import unconfirmed_fill_path

    resolved = unconfirmed_fill_path().resolve()
    assert resolved != REAL_TRACE.resolve(), (
        "a test resolves the unconfirmed-fill trace to the repository file; reconciliation "
        "reads every line there as a real unrecorded fill"
    )
    assert REPO not in resolved.parents, f"trace path {resolved} is inside the repository"


def test_a_failed_post_in_a_test_leaves_the_repository_trace_untouched():
    from finance.fill_posting import record_fill_in_one_transaction, unconfirmed_fill_path

    before = _fingerprint(REAL_TRACE)
    state, reason = record_fill_in_one_transaction(
        order_ref="ord-pollution-probe",
        account_id="acct-probe",
        symbol="XAUUSD",
        side="BUY",
        quantity=1.0,
        price=2000.0,
        session_factory=_BrokenSession,
    )
    assert state == "unconfirmed", reason
    assert _fingerprint(REAL_TRACE) == before, "the test appended a fill to the repository's trace"

    lines = unconfirmed_fill_path().read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["order_ref"] for line in lines] == ["ord-pollution-probe"], (
        "the redirected trace is per test: it must hold exactly this test's line"
    )


def test_the_guard_fails_a_test_that_changed_the_trace(tmp_path):
    """The conftest guard itself: a changed file is a failure, an unchanged one is not."""
    from tests.conftest import _hopefx_check_unconfirmed_trace_unchanged, _hopefx_trace_fingerprints

    watched = tmp_path / "var" / "state" / "unconfirmed_fills.jsonl"
    before = _hopefx_trace_fingerprints([watched])
    _hopefx_check_unconfirmed_trace_unchanged(before)  # unchanged: no failure

    watched.parent.mkdir(parents=True)
    watched.write_text('{"order_ref": "planted"}\n', encoding="utf-8")
    with pytest.raises(pytest.fail.Exception, match="unconfirmed-fill trace"):
        _hopefx_check_unconfirmed_trace_unchanged(before)

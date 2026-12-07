# Work in progress, NOT verified — for after PR #420 merges

Pushed on 2026-12-07 with the owner's permission, without the pre-commit gates,
because it is unfinished. Nothing here is part of PR #420.

1. Coverage-gate pairing fix (`scripts/pre_commit_coverage.py::_imports_module`):
   `finance.` matched inside `yfinance.`, charging ten unrelated test files to
   `finance/__init__.py`. The rule change and
   `tests/unit/test_coverage_gate_pairs_only_real_imports.py` are written.
   NOT done: measuring every module whose paired test set changes (some may
   fall below their 80% floor once wrongly credited tests are removed), the
   documentation, and a run through the hooks.
2. `finance-init-lint.patch`: the held-back lint-only edit to
   `finance/__init__.py` (take only that file's hunk). Apply after item 1.
3. Not started: the four defects in `news/geopolitical_risk.py` pinned by
   strict xfail tests in `tests/unit/test_geopolitical_risk_sources_and_clients.py`
   (first: every source down reads as "bearish"; it must mean no trade).

See `docs/ai/MASTER_OUTSTANDING.md` §A31 items 32-38 on the PR branch.

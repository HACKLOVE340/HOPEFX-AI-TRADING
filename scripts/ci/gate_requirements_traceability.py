#!/usr/bin/env python3
"""Gate: the requirements-to-test matrix must describe this tree, and coverage may not regress.

    python scripts/ci/gate_requirements_traceability.py            # check
    python scripts/requirements_traceability.py --generate         # refresh the matrix

The measurement lives in `scripts/requirements_traceability.py`; this wrapper exists so the
checker is a gate like the other 46 — discoverable by `scripts/gate_evidence.py --generate`,
runnable by CI without knowing the tool's flags, and unable to be "checked" by reading a
document. Two failure modes, both real:

  STALE      the matrix counted a different number of requirements than the tree yields now,
             which means the document is describing an older repository while still looking
             current. That is the failure `scripts/doc_metrics.py` was written for, applied to
             a figure nobody wrote by hand.
  REGRESSION a requirement that had test evidence lost it — typically a test file renamed or
             deleted. No test run notices this, because the removed test passes by not
             existing.

Exit codes follow the repository's convention: 0 pass, 1 fail, 2 UNMEASURED (the matrix or one
of its sources could not be read, which is not a clean result and must not be reported as one).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from scripts.requirements_traceability import TraceabilityBroken, check, paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print only the verdict line (machine mode)")
    parser.add_argument("--root", type=Path, default=REPO, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    root = args.root.resolve()

    try:
        code, message = check(root)
    except TraceabilityBroken as exc:
        # A source the tool cannot read is not a clean result and not a coverage failure: it is
        # the same exit 2 `doc_metrics.py` and the invariant gates use, so "we could not tell"
        # never arrives dressed as either PASS or as a regression someone has to triage.
        code, message = 2, f"UNMEASURED — {exc}"
    if not paths(root)[0].is_file():
        # `check` already says so; this guard exists so a fresh clone gets the remedy in the
        # same breath as the failure rather than two commands later.
        message = f"{message} — generate it: python scripts/requirements_traceability.py --generate"
    if args.json:
        print(
            f'{{"verdict": "{"PASS" if code == 0 else "UNMEASURED" if code == 2 else "FAIL"}", "reason": {message!r}}}'
        )
    elif code == 0:
        print(f"[gate-requirements-traceability] PASS — {message}")
    else:
        print(f"[gate-requirements-traceability] {'UNMEASURED' if code == 2 else 'FAIL'} — {message}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())

"""Guard: no test module may put the ``tests/`` directory on ``sys.path``.

``tests/support/`` is a package. Putting ``tests/`` in front of the repo root
makes ``import support`` resolve to it instead of the top-level
``support`` package, so ``support.answering`` disappears. The failure only
appears when the offending file is collected before the support tests, which is
why it looked like a flaky run rather than a broken import.
"""

from __future__ import annotations

import re
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]

# The bad form: a path built from ``__file__`` that stops at ``tests/``.
_BAD = re.compile(r"sys\.path\.(insert|append)\([^\n]*__file__\)?\.(resolve\(\)\.)?parent\.parent\)")


def test_no_test_module_inserts_the_tests_directory_on_sys_path():
    offenders = []
    for path in sorted(TESTS.rglob("*.py")):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if _BAD.search(line):
                offenders.append(f"{path.relative_to(TESTS.parent)}:{lineno}")
    assert not offenders, "these insert tests/ on sys.path and shadow the support package: " + ", ".join(offenders)


def test_the_top_level_support_package_wins_after_test_collection():
    from support import answering

    assert hasattr(answering, "answer_question")
    assert Path(answering.__file__).resolve().parent.name == "support"
    assert Path(answering.__file__).resolve().parent.parent == TESTS.parent

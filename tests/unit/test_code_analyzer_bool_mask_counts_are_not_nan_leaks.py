"""A count of a boolean mask cannot be NaN, so the nan_leak rule must not flag it.

`(x > 0).sum()`, `(~keep).sum()` and `df.index.duplicated().sum()` reduce a
boolean array: every element is True or False, and the sum of an empty boolean
array is 0. The rule matched `).sum()` textually and reported each one at HIGH
severity. `.mean()` of a mask is still flagged: an empty mask's mean is NaN.
"""

from __future__ import annotations

import pytest

from security.code_analyzer import scan_file

pytestmark = pytest.mark.unit


@pytest.fixture
def tmp_path():
    # pytest's tmp_path contains "/test", which the analyzer treats as a test file.
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory(prefix="nanprobe-") as d:
        yield Path(d)


def _nan_leaks(tmp_path, line: str) -> list:
    src = tmp_path / "probe_module.py"
    src.write_text("import numpy as np\nimport pandas as pd\n\n\ndef f(x, df, keep, net):\n    return " + line + "\n")
    return [i for i in scan_file(src) if i.category == "nan_leak"]


@pytest.mark.parametrize(
    "line",
    [
        "int((x > 0).sum())",
        "int((~keep).sum())",
        "int(df.index.duplicated().sum())",
        "int(df[['a']].isna().any(axis=1).sum())",
        "int((df['high'] < df[['open', 'close']].max(axis=1)).sum())",
        "int((df['volume'] == 0).sum())",
    ],
)
def test_a_boolean_count_is_not_a_nan_leak(tmp_path, line):
    assert _nan_leaks(tmp_path, line) == []


@pytest.mark.parametrize("line", ["float((net > 0).mean())", "x.rolling(5).sum()", "np.log(x)", "(x + 1).sum()"])
def test_real_aggregations_are_still_flagged(tmp_path, line):
    assert _nan_leaks(tmp_path, line), line

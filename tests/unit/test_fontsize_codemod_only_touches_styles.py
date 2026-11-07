# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The fontSize codemod may only rewrite a numeric size that is provably CSS.

DENSITY-CANNOT-REACH, ADR 0030. `scripts/frontend_size_codemod.py` has done the
exact textual substitutions since 2026-09 and then stopped, because what was
left needed a DECISION (12px sits between `--fs-small` and `--fs-label`) and
because a text rewrite cannot tell a React style object from a chart option
object that also takes `fontSize` as a number.

`frontend/scripts/fontsize_to_tokens.cjs` does that job with the TypeScript
parser, so the distinction is structural. The failure it must not have is
asymmetric:

* Rewriting `{ fontSize: 12 }` inside a `recharts` axis option produces
  `var(--fs-small)`, which recharts cannot parse — a chart that silently loses
  its labels, or a throw at render.
* Refusing to rewrite a real style object costs one rounded literal, counted by
  the ratchet.

So the tests below drive the codemod against throwaway trees (`--root`) rather
than only against the real one, where a wrong conversion has already been
applied by the time anybody looks. Each refusal is asserted from a file that
would break if it were converted, not from reading the source.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
FRONTEND = REPO / "frontend"
CODEMOD = FRONTEND / "scripts" / "fontsize_to_tokens.cjs"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None or not CODEMOD.exists(),
    reason="node or the codemod is not available",
)


def _tree(tmp_path: Path, body: str) -> Path:
    src = tmp_path / "src" / "pages"
    src.mkdir(parents=True)
    (src / "A.tsx").write_text(body, encoding="utf-8")
    return tmp_path / "src"


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", str(CODEMOD), "--root", str(root), *args],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _apply(tmp_path: Path, body: str) -> tuple[str, subprocess.CompletedProcess[str]]:
    root = _tree(tmp_path, body)
    result = _run(root, "--apply")
    return (root / "pages" / "A.tsx").read_text(encoding="utf-8"), result


def test_a_jsx_style_attribute_becomes_a_token(tmp_path):
    out, result = _apply(tmp_path, 'export const A = () => <p style={{ fontSize: 12 }}>hi</p>;\n')
    assert "fontSize: 'var(--fs-small)'" in out
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_default_tier_does_not_move():
    """The anchor of the whole codemod: equal at `promax` is the only safe swap.

    Every value in the codemod's `MAP` has a step whose default-tier value is
    that exact number. If one did not, the conversion would move a pixel for
    everybody at the default density — the one thing the whole DENSITY decision
    promised it would not do.
    """
    css = (REPO / "frontend" / "src" / "index.css").read_text(encoding="utf-8")
    default = css.split("[data-density=")[0]
    expected = {
        "--fs-nano": "10",
        "--fs-tiny": "11",
        "--fs-label": "11.5",
        "--fs-small": "12",
        "--fs-caption": "12.5",
        "--fs-body": "13",
        "--fs-body-lg": "14",
        "--fs-value": "15",
        "--fs-title": "17",
        "--fs-head": "21",
        "--fs-hero": "28",
        "--fs-display-sm": "34",
        "--fs-display": "38",
        "--fs-display-lg": "52",
    }
    for token, px in expected.items():
        found = re.search(rf"{token}:\s*{re.escape(px)}(?:px)?;", default)
        assert found, f"{token} is not {px} at the default tier"


def test_a_CSSProperties_typed_object_becomes_a_token(tmp_path):
    body = (
        "import type { CSSProperties } from 'react';\n"
        "export const badge: CSSProperties = { fontSize: 11, color: '#fff' };\n"
    )
    out, _ = _apply(tmp_path, body)
    assert "fontSize: 'var(--fs-tiny)'" in out


def test_an_asserted_object_literal_is_typed_enough(tmp_path):
    """`{ … } as React.CSSProperties` inside an untyped const is a style table.

    EliteDashboard holds twelve of these. The walk used to stop at the untyped
    `const s = { … }` and call every entry ambiguous.
    """
    body = (
        "const s = {\n"
        "  label: { fontSize: 14 } as React.CSSProperties,\n"
        "  page: { padding: 8 } as React.CSSProperties,\n"
        "};\nexport default s;\n"
    )
    out, result = _apply(tmp_path, body)
    assert "fontSize: 'var(--fs-body-lg)'" in out
    assert "Ambiguous" not in result.stdout


def test_an_arrow_returning_css_properties_is_typed(tmp_path):
    """`const badge = (v: string): React.CSSProperties => ({ … })` — as in
    ProfessionalControlPlane. The variable has no type; the arrow does."""
    body = (
        "const badge = (v: string): React.CSSProperties => ({ fontSize: 11, color: v });\n"
        "export default badge;\n"
    )
    out, _ = _apply(tmp_path, body)
    assert "fontSize: 'var(--fs-tiny)'" in out


def test_an_ambiguous_size_blocks_check_without_writing(tmp_path):
    body = "const chart = { grid: { fontSize: 12 } };\nexport default chart;\n"
    root = _tree(tmp_path, body)
    assert _run(root, "--check").returncode == 1
    assert "fontSize: 12" in (root / "pages" / "A.tsx").read_text(encoding="utf-8")


def test_a_chart_option_object_is_left_alone(tmp_path):
    """recharts takes a NUMBER. `var(--fs-small)` there is a broken chart.

    An unannotated object literal is where a style object and a chart options
    object are the same bytes, so it is reported as ambiguous and blocks
    `--check` rather than being guessed at. This is the case the first version
    of the script got wrong.
    """
    body = (
        "const options = { xAxis: { tick: { fontSize: 12 } } };\n"
        "export default options;\n"
    )
    out, result = _apply(tmp_path, body)
    assert "fontSize: 12" in out
    assert "var(--fs" not in out
    assert "Ambiguous" in result.stdout
    assert "no CSSProperties type" in result.stdout


def test_a_size_handed_to_a_call_is_left_alone(tmp_path):
    body = "export const opts = makeChart({ fontSize: 12 });\n"
    out, result = _apply(tmp_path, body)
    assert "fontSize: 12" in out
    assert "in call-argument" in result.stdout


def test_an_expression_is_never_rewritten(tmp_path):
    """`13 + offset` has no step, and rewriting the expression is unsafe."""
    body = "export const A = ({ offset }: { offset: number }) => <p style={{ fontSize: 13 + offset }}>x</p>;\n"
    out, _ = _apply(tmp_path, body)
    assert "fontSize: 13 + offset" in out


def test_a_value_with_no_step_is_reported_and_blocks_check(tmp_path):
    """19px is between `--fs-title` and `--fs-head`; it needs a decision, not a guess."""
    root = _tree(tmp_path, "export const A = () => <p style={{ fontSize: 19 }}>x</p>;\n")
    result = _run(root, "--check")
    assert result.returncode == 1
    assert "No step equals these yet" in result.stdout
    assert (root / "pages" / "A.tsx").read_text(encoding="utf-8").count("fontSize: 19") == 1


def test_an_icon_wrapper_hands_the_size_to_the_svg(tmp_path):
    body = (
        "import { Link2 } from 'lucide-react';\n"
        "export const A = () => <div style={{ fontSize: 36 }}><Link2 size=\"1em\" /></div>;\n"
    )
    out, _ = _apply(tmp_path, body)
    assert '<Link2 size={36} />' in out
    assert "fontSize" not in out
    assert "style=" not in out


def test_an_icon_wrapper_keeps_the_other_properties(tmp_path):
    body = (
        "import { Link2 } from 'lucide-react';\n"
        "export const A = () => (\n"
        '  <div style={{ fontSize: 32, color: "#888" }}><Link2 size="1em" /></div>\n'
        ");\n"
    )
    out, _ = _apply(tmp_path, body)
    assert '<Link2 size={32} />' in out
    assert 'color: "#888"' in out
    assert "fontSize" not in out


def test_a_jsx_element_icon_is_also_rewritten(tmp_path):
    """The first version of this lane required a JsxElement and matched nothing."""
    body = (
        "import { Zap } from 'lucide-react';\n"
        "export const A = () => <div style={{ fontSize: 40 }}><Zap size=\"1em\"></Zap></div>;\n"
    )
    out, _ = _apply(tmp_path, body)
    assert "size={40}" in out


def test_a_wrapper_whose_child_is_not_an_em_icon_is_not_a_wrapper(tmp_path):
    """`<Zap size={24}/>` already carries its own size; the style is a style.

    32px has no step — `--fs-hero` is 26, `--fs-display-sm` is 34 — so the style
    stays numeric and is reported for a decision. That is the honest outcome: the
    icon wrapper lane is for `size="1em"` and nothing else.
    """
    body = (
        "import { Zap } from 'lucide-react';\n"
        "export const A = () => <div style={{ fontSize: 32 }}><Zap size={24} /></div>;\n"
    )
    out, result = _apply(tmp_path, body)
    assert "fontSize: 32" in out
    assert "No step equals these yet" in result.stdout


def test_check_exits_zero_on_a_clean_tree(tmp_path):
    root = _tree(tmp_path, "export const A = () => <p style={{ fontSize: 'var(--fs-small)' }}>x</p>;\n")
    result = _run(root, "--check")
    assert result.returncode == 0, result.stdout
    assert "would convert 0" in result.stdout


def test_the_live_tree_has_nothing_left_to_convert():
    """The floor against the repository itself, and the reason this ran at all.

    If this fails, either a new inline size arrived (run the codemod, do not
    raise anything) or the codemod's scan stopped finding `frontend/src` — which
    also reports zero. The count is asserted as zero rather than "small".
    """
    result = subprocess.run(
        ["node", str(CODEMOD), "--check"],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "would convert 0 literal size(s) and 0 icon wrapper(s)" in result.stdout

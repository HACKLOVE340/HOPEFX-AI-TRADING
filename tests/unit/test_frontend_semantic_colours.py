# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A colour sweep that repaints surfaces is a redesign, not a refactor.

`#22c55e` is `--bull`. `#450a0a` is a tinted *background*. `#334155` is a
surface, `#3b82f6` is the accent blue used 255 times, and a chart series colour
has to be a literal because a canvas cannot resolve `var(--ok)`. A sweep that
went by hue would move all of them, and no test in this repository would notice,
because a wrong colour still renders.

So these tests are mostly about what the tool *refuses*: it converts a literal
that equals a token's value in a foreground role, and it declines everything
else, with the reason counted rather than dropped silently.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from frontend_semantic_colours import (
    SRC,
    _line_role,
    _literal_role,
    apply_changes,
    scan,
    token_owners,
    token_values,
)


@pytest.fixture
def tokens() -> dict[str, str]:
    return token_values()


def _write(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


class TestItReadsTheDesignSystem:
    def test_the_palette_comes_from_the_stylesheet(self, tokens):
        """The map is derived, so a retuned palette retunes the sweep.

        This used to pin three literal values — `#22c55e` is `--bull`, `#42d392`
        is `--ok`, `#f43f5e` is `--bear`. It was red at `0c1d664` with
        `KeyError: '#f43f5e'`, because the bear role had since been retuned to
        `#f54966`/`#c22f2f`: the map had correctly followed the stylesheet and
        the test had not. A test that freezes a value contradicts the property
        it claims to measure, so it now asserts the property — every role the
        sweep converts *to* resolves from the stylesheet, and the map is big
        enough that "it parsed nothing" cannot pass.

        Measured 2026-10-16: 110 token values, 2 of which are near-miss tier-2
        shades rather than roles; `--bull`/`--ok` keep the values they had.
        """
        assert len(tokens) > 50, f"only {len(tokens)} token values found"

        # The roles must be reachable BY VALUE from the stylesheet, whichever
        # hex the stylesheet currently gives them.
        owners = token_owners()
        for role in ("--bull", "--bear", "--ok", "--failed", "--warn"):
            mine = [lit for lit, names in owners.items() if role in names]
            assert mine, f"the stylesheet defines no value for {role} — the sweep could never reach it"
            assert all(lit in tokens for lit in mine if len(set(owners[lit])) == 1), (
                f"{role}'s own value is not in the derived map, so a site using it is not convertible"
            )

        # And bull/bear must not be the same colour, or a conversion could not
        # be told apart from a no-op.
        assert tokens["#22c55e"] == "--bull"
        assert set(owners["#22c55e"]) != set(owners[[lit for lit, n in owners.items() if "--bear" in n][0]])

    def test_the_positive_control_on_a_tree_it_has_never_seen(self, tmp_path, tokens):
        """A scan that finds nothing looks exactly like a clean tree.

        This plants a foreground site for every convertible value and asserts
        the scan finds all of them and names the right token for each. It runs
        against a fixture tree rather than the repository on purpose: a control
        measured on the real tree reads whatever work is left, so it decays
        towards zero as the sweep does its job and then has to be weakened.
        This one stays a control however much of the palette gets converted.
        """
        planted = sorted(tokens.items())[:45]
        assert len(planted) == 45, "the palette shrank below what this control plants"
        paths = [
            _write(
                tmp_path,
                f"Planted{i}.tsx",
                f"export const A = () => <i style={{{{ color: '{literal}' }}}} />;\n",
            )
            for i, (literal, _token) in enumerate(planted)
        ]
        report = scan(paths, tokens)
        assert len(report.changes) == len(planted), (
            f"planted {len(planted)} foreground sites, the scan found {len(report.changes)}"
        )
        assert apply_changes(paths, tokens) == len(planted)
        for path, (literal, token) in zip(paths, planted, strict=True):
            body = path.read_text(encoding="utf-8")
            assert f"var({token})" in body, f"{literal} became the wrong token in {path.name}"
            assert literal not in body

    def test_the_real_tree_is_measured_and_its_exclusions_are_not_vacuous(self, tokens):
        """The exclusions must still be exercised by the real repository.

        A refusal rule whose counter is always zero is indistinguishable from a
        rule that no longer matches anything, which would mean the tree had
        drifted away from what the sweep was written for.

        This asserted `skipped_attribute > 0` until 2026-10-16, when it failed:
        the sweep had converted every skippable SVG attribute in the tree, so the
        counter was legitimately 0 and the assertion had decayed into "the sweep
        must not succeed". That is the failure mode the sibling positive-control
        test names in its own docstring — *"a control measured on the real tree
        reads whatever work is left, so it decays towards zero as the sweep does
        its job"* — and the remedy is the one that test already uses: prove the
        refusal on a **planted** tree, and keep only the assertions on the real
        tree that stay true however much of the palette is converted.
        """
        report = scan(sorted(SRC.rglob("*.tsx")), tokens)
        assert report.refused_files, "no refused files — the exclusions would be vacuous"
        assert report.skipped_surface > 0, "no surfaces declined — chrome would be at risk"

    def test_the_svg_attribute_refusal_is_alive(self, tmp_path, tokens):
        """Planted, because the real tree has no skippable attribute left.

        `stroke="var(--failed)"` does not resolve — a presentation attribute is
        not a CSS declaration — so the refusal has to keep working even though
        nothing in the repository currently triggers it.
        """
        path = _write(tmp_path, "Icon.tsx", 'export const A = () => <path stroke="#f36d78" />;\n')
        report = scan([path], tokens)
        assert report.skipped_attribute == 1, "the attribute refusal no longer matches anything"
        assert apply_changes([path], tokens) == 0
        assert "#f36d78" in path.read_text(encoding="utf-8")

    def test_prose_is_not_code(self, tmp_path, tokens):
        """A colour inside a comment is an explanation, not a site to convert.

        Both of the two remaining "convertible sites" this scanner reported on
        the real tree were comments — the F-122 notes in `AIChartDashboard.tsx`
        and `CryptoCheckout.tsx`. Applying the sweep's own `apply_changes` to
        them would have rewritten *why a colour was rejected* into a `var()`
        that does not resolve in a comment either, and counted it as work done.
        The counters are asserted as well as the outcome: a scanner that
        silently ignores prose is indistinguishable from one whose pattern
        stopped matching.
        """
        path = _write(
            tmp_path,
            "Noted.tsx",
            "// #1063d0 measured 3.44:1 on this page's own dark ground (F-122)\n"
            "/* #f7931a measures 1.92:1 as text on the light card */\n"
            "export const A = () => <i style={{ color: '#22c55e' }} />;  // was #f36d78\n",
        )
        report = scan([path], tokens)
        assert [c.literal for c in report.changes] == ["#22c55e"], (
            "a literal inside a comment was offered for conversion"
        )
        assert report.skipped_prose == 3, f"prose counter read {report.skipped_prose}, expected 3"
        assert apply_changes([path], tokens) == 1
        body = path.read_text(encoding="utf-8")
        assert "#1063d0 measured 3.44:1" in body, "the explanation was rewritten"
        assert "#f7931a measures 1.92:1" in body
        assert "// was #f36d78" in body
        assert "var(--bull)" in body

    def test_a_string_the_code_matches_against_is_refused(self, tmp_path, tokens):
        """Converting a lookup key changes behaviour rather than appearance."""
        path = _write(
            tmp_path,
            "Looks.tsx",
            "const MAP = { '#22c55e': 'up' };\nexport const pick = (k: string) => k === '#42d392' ? 'ok' : MAP[k];\n",
        )
        report = scan([path], tokens)
        assert apply_changes([path], tokens) == 0
        assert report.skipped_string == 2, f"string counter read {report.skipped_string}, expected 2"


class TestTheWriterAgreesWithTheReport:
    def test_every_file_the_report_declines_is_left_byte_identical(self, tmp_path, tokens):
        """The sweep's report and its writer may not disagree about a file.

        They did. `scan` had learned to skip comments, to require a colour
        declaration and to leave strings the code matches against; `apply_changes`
        still had the older, blunter rule, so the report could print *0 changes*
        while the writer returned 1 and rewrote a lookup key into `var(--bull)`.
        This is the property that closes it: for a battery of shapes the report
        declines, the writer must leave the bytes alone — and for the shapes it
        accepts, the writer must change exactly the literals reported.
        """
        shapes = {
            "Key.tsx": "const MAP = { '#22c55e': 'up' };\n",
            "Compared.tsx": "export const same = (k: string) => k === '#42d392';\n",
            "Comment.tsx": "// #1063d0 was rejected here (F-122)\nexport const A = 1;\n",
            "InlineComment.tsx": "export const A = () => <i style={{ color: '#22c55e' }} />;  // was #f36d78\n",
            "BlockComment.tsx": "/*\n #f7931a is 1.92:1 as text\n*/\nexport const A = 2;\n",
            "Attribute.tsx": 'export const A = () => <path stroke="#f36d78" />;\n',
            "Surface.tsx": "export const A = () => <div style={{ backgroundColor: '#450a0a' }} />;\n",
            "Negative.tsx": "export const A = () => <i style={{ color: '#f36d78' }} />;\n",
        }
        paths = [_write(tmp_path, name, body) for name, body in shapes.items()]
        before = {p: p.read_text(encoding="utf-8") for p in paths}
        report = scan(paths, tokens)
        changed = apply_changes(paths, tokens)

        accepted = {c.path for c in report.changes}
        assert changed == len(accepted), (
            f"the report found {len(accepted)} convertible site(s) in {sorted(accepted)} "
            f"but the writer changed {changed} file(s)"
        )
        for path in paths:
            # `_rel` gives a repo-relative name inside the tree and an absolute
            # one outside it; a tmp file is the second case.
            name = path.as_posix()
            if name in accepted:
                assert path.read_text(encoding="utf-8") != before[path], f"{name} was reported but not written"
            else:
                assert path.read_text(encoding="utf-8") == before[path], (
                    f"{name} was declined by the report and rewritten by the writer"
                )

    def test_the_report_and_the_writer_agree_on_the_real_tree(self, tokens):
        """The same property, measured on every `.tsx` the sweep would touch."""
        files = sorted(SRC.rglob("*.tsx"))
        report = scan(files, tokens)
        assert report.changes == [], (
            "the sweep has work left; run `python scripts/frontend_semantic_colours.py --apply` "
            f"and land it — {[(c.path, c.line, c.literal) for c in report.changes][:5]}"
        )
        # Nothing to write means the writer must be a no-op on the whole tree.
        assert apply_changes(files, tokens) == 0


class TestWhatItConverts:
    def test_a_foreground_status_colour_becomes_its_token(self, tmp_path, tokens):
        path = _write(tmp_path, "Ok.tsx", "export const A = () => <i style={{ color: '#22c55e' }} />;\n")
        assert apply_changes([path], tokens) == 1
        assert "var(--bull)" in path.read_text(encoding="utf-8")

    def test_a_style_declaration_is_converted_and_an_attribute_is_not(self, tmp_path, tokens):
        """`stroke="var(--failed)"` does not resolve: a presentation attribute is
        not a CSS declaration, so the icon would silently lose its colour."""
        path = _write(
            tmp_path,
            "Icon.tsx",
            "export const A = () => <path stroke=\"#f36d78\" style={{ stroke: '#f36d78' }} />;\n",
        )
        assert apply_changes([path], tokens) == 1
        body = path.read_text(encoding="utf-8")
        assert "style={{ stroke: 'var(--failed)' }}" in body
        assert 'stroke="#f36d78"' in body, "the attribute form was rewritten and would not resolve"

    def test_it_is_idempotent(self, tmp_path, tokens):
        path = _write(tmp_path, "Twice.tsx", "export const A = () => <i style={{ color: '#42d392' }} />;\n")
        assert apply_changes([path], tokens) == 1
        after_first = path.read_text(encoding="utf-8")
        assert apply_changes([path], tokens) == 0, "a second pass considered the file dirty"
        assert path.read_text(encoding="utf-8") == after_first


class TestWhatItRefuses:
    def test_a_value_several_tokens_share_is_not_converted(self, tokens):
        """`#ffffff` is five different roles, and guessing one is a role error.

        It is the value of `--surface` and of `--accent-ink`, and `--accent-ink`
        is near-black in the dark scheme: a "white" that becomes invisible text
        is worse than a literal.
        """
        assert "#ffffff" not in tokens, "an ambiguous value was treated as convertible"
        assert "#c9a96a" not in tokens, "`--accent` and `--holo` share this value"

    def test_the_ambiguity_is_reported_rather_than_hidden(self):
        owners = token_owners()
        assert len(owners["#ffffff"]) > 1
        assert "--accent-ink" in owners["#ffffff"]

    def test_a_file_that_parses_its_colours_is_refused(self, tmp_path, tokens):
        """`hub/a11yContrast.ts` computes contrast ratios from its palette."""
        body = (
            "const lum = (hex: string) => parseInt(hex.slice(1, 3), 16) / 255;\n"
            "export const ratio = (a: string, b: string) => lum(a) / lum(b);\n"
            "export const PALETTE = { accent: '#7dd3fc' };\n"
        )
        path = _write(tmp_path, "Contrast.ts", body)
        report = scan([path], tokens)
        assert apply_changes([path], tokens) == 0
        assert "#7dd3fc" in path.read_text(encoding="utf-8")
        assert "parses its colours" in report.refused_files[0]

    def test_a_tinted_background_is_a_surface_not_a_role(self, tmp_path, tokens):
        body = "export const A = () => <div style={{ backgroundColor: '#450a0a' }} />;\n"
        path = _write(tmp_path, "Surface.tsx", body)
        report = scan([path], tokens)
        assert apply_changes([path], tokens) == 0
        assert path.read_text(encoding="utf-8") == body
        assert report.skipped_surface == 1

    def test_a_gradient_and_a_shadow_are_effects(self, tmp_path, tokens):
        body = (
            "export const A = () => <div style={{\n"
            "  background: 'linear-gradient(90deg, #42d392, #f36d78)',\n"
            "  boxShadow: '0 0 12px #42d392',\n"
            "}} />;\n"
        )
        path = _write(tmp_path, "Effects.tsx", body)
        assert apply_changes([path], tokens) == 0
        assert path.read_text(encoding="utf-8") == body

    def test_a_chart_file_is_reported_and_left_alone(self, tmp_path, tokens):
        """A canvas cannot resolve `var(--ok)`; those files need a person."""
        body = (
            "import { createChart } from 'lightweight-charts';\n"
            "export const A = () => <div style={{ color: '#22c55e' }} />;\n"
        )
        path = _write(tmp_path, "Chart.tsx", body)
        report = scan([path], tokens)
        assert report.refused_files == [f"{path.as_posix()} (chart canvas)"]
        assert report.changes == []
        assert apply_changes([path], tokens) == 0
        assert path.read_text(encoding="utf-8") == body

    def test_a_2d_canvas_file_is_refused(self, tmp_path, tokens):
        """`ctx.fillStyle = 'var(--ok)'` is ignored, and the drawing goes uncoloured."""
        body = (
            "export const A = () => <canvas ref={ref} />;\n"
            "export function paint(ctx: CanvasRenderingContext2D, tone: string) { ctx.fillStyle = tone; }\n"
        )
        path = _write(tmp_path, "Canvas.tsx", body)
        report = scan([path], tokens)
        assert apply_changes([path], tokens) == 0
        assert report.changes == []
        assert "2D canvas" in report.refused_files[0]

    def test_a_hex_alpha_concatenation_refuses_the_whole_file(self, tmp_path, tokens):
        """`${colours[ok]}55` becomes `var(--ok)55`, which the browser drops."""
        body = (
            "const colours: Record<string, string> = { ok: '#42d392' };\n"
            "export const A = ({ tone }: { tone: string }) => (\n"
            "  <span style={{ background: `${colours[tone]}12`, border: `1px solid ${colours[tone]}55` }} />\n"
            ");\n"
        )
        path = _write(tmp_path, "Alpha.tsx", body)
        report = scan([path], tokens)
        assert apply_changes([path], tokens) == 0
        assert "#42d392" in path.read_text(encoding="utf-8")
        assert "hex-alpha" in report.refused_files[0]

    def test_the_near_miss_status_palette_is_reported_not_applied(self, tmp_path, tokens):
        """`#4ade80` means ok but is not `--ok` (#42d392): a pixel would move."""
        body = "export const A = () => <i style={{ color: '#4ade80' }} />;\n"
        path = _write(tmp_path, "Near.tsx", body)
        report = scan([path], tokens)
        assert apply_changes([path], tokens) == 0
        assert path.read_text(encoding="utf-8") == body
        assert report.skipped_tier2 == 1

    def test_the_palette_itself_is_never_rewritten(self, tokens):
        """`index.css` defines the values; rewriting it would be circular."""
        report = scan([SRC / "index.css"], tokens)
        assert report.changes == []

    def test_a_test_file_is_left_alone(self, tmp_path, tokens):
        body = "expect(el).toHaveStyle('color: #22c55e');\n"
        path = _write(tmp_path, "colours.test.tsx", body)
        assert apply_changes([path], tokens) == 0
        assert path.read_text(encoding="utf-8") == body


class TestTheRoleTestItself:
    @pytest.mark.parametrize(
        ("line", "expected"),
        [
            ("    color: '#22c55e',", "safe"),
            ("    stroke: '#22c55e',", "safe"),
            ('<path stroke="#f36d78" />', "safe"),
            ("    backgroundColor: '#22c55e',", "surface"),
            ("    boxShadow: '0 0 4px #22c55e',", "surface"),
            ("    border: '1px solid #22c55e',", "surface"),
            ("    background: 'rgba(0,0,0,.4)',", "surface"),
            ("    marginTop: 1,", "safe"),
        ],
    )
    def test_it_knows_a_surface_from_a_line_worth_inspecting(self, line, expected):
        assert _line_role(line) == expected

    def test_it_knows_a_declaration_from_a_presentation_attribute(self):
        """The distinction that decides whether a var() would resolve."""
        assert _literal_role("  color: '#22c55e',", 9) == "declaration"
        assert _literal_role("  stroke: '#22c55e',", 10) == "declaration"
        assert _literal_role('  <path stroke="#f36d78" />', 15) == "attribute"
        assert _literal_role('  <path fill="#f36d78" />', 13) == "attribute"

    def test_it_judges_each_literal_on_a_mixed_line_separately(self):
        line = "  <path stroke=\"#f36d78\" style={{ stroke: '#f36d78' }} />"
        first = line.index("#")
        second = line.index("#", first + 1)
        assert _literal_role(line, first) == "attribute"
        assert _literal_role(line, second) == "declaration"
